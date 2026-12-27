"""Template-based answers for offline mode. No language model is involved."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from aviation_copilot.evidence.collector import EvidenceLedger
from aviation_copilot.retrieval.knowledge_base import tokenize
from aviation_copilot.schemas import Statement

MAX_PASSAGES = 3


@dataclass
class Draft:
    answer: str
    summary: str
    findings: list[Statement] = field(default_factory=list)
    recommendations: list[Statement] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)


def _quote(text: str) -> str:
    return "\n".join(f"> {line}" if line.strip() else ">" for line in text.splitlines())


def _relevant(question: str, texts: list[str]) -> list[int]:
    """Passages that share the question's terms, best first, chosen to cover all its terms.

    A term counts less the more of the passages contain it, so the term that separates them (such as
    FEASIBLE among passages that all mention CP-SAT) decides. Each choice prefers terms that are not
    covered yet, so a question about two concepts gets a passage on both. Ties keep retrieval order.
    """
    terms = set(tokenize(question))
    found = [terms & set(tokenize(t)) for t in texts]
    frequency = Counter(term for f in found for term in f)

    def weight(matched: set[str]) -> float:
        return sum(1 / frequency[term] for term in matched)

    best = max((weight(f) for f in found), default=0)
    remaining = [i for i, f in enumerate(found) if f]
    covered: set[str] = set()
    chosen: list[int] = []
    while remaining:
        i = max(remaining, key=lambda i: (weight(found[i] - covered), weight(found[i]), -i))
        remaining.remove(i)
        if found[i] - covered or weight(found[i]) >= best / 2:
            chosen.append(i)
            covered |= found[i]
    return chosen or list(range(len(texts)))


def compose(question: str, ledger: EvidenceLedger, assumptions: list[str]) -> Draft:
    parts: list[str] = []
    findings: list[Statement] = []
    recommendations: list[Statement] = []
    if assumptions:
        parts.append(" ".join(f"*{a}*" for a in assumptions))
    analytical = [e for e in ledger.items if not e.passage]
    for item in analytical:
        output = ledger.outputs[item.id]
        if len(analytical) > 1:
            parts.append(f"**{output.summary}**")
        parts.append("\n".join(f"- {f} [{item.id}]" for f in output.findings) or output.summary)
        findings += [Statement(text=f, evidence_ids=[item.id]) for f in output.findings]
        recommendations += [
            Statement(text=r, evidence_ids=[item.id]) for r in output.recommendations
        ]
        if not output.findings:
            parts[-1] += f" [{item.id}]"
    passages = [e for e in ledger.items if e.passage]
    if passages:
        texts = [
            f"{e.passage.title} {e.passage.section} {e.passage.text}" for e in passages if e.passage
        ]
        chosen = [passages[i] for i in _relevant(question, texts)][:MAX_PASSAGES]
        parts.append(
            "**From the knowledge base**"
            if analytical
            else "The knowledge base states the following."
        )
        for item in chosen:
            assert item.passage is not None
            parts.append(f"*{item.title}* [{item.id}]\n\n{_quote(item.passage.text)}")
            first = re.split(r"(?<=[.!?])\s+", item.passage.text.replace("\n", " ").strip())[0]
            findings.append(Statement(text=first, evidence_ids=[item.id]))
    summary = (
        ledger.outputs[analytical[0].id].summary
        if analytical
        else f"Passages from {len({e.passage.document_id for e in passages if e.passage})} document(s)."
    )
    return Draft(
        answer="\n\n".join(parts),
        summary=summary,
        findings=findings,
        recommendations=recommendations,
        limitations=["Written from templates and quoted passages, without a language model."],
    )
