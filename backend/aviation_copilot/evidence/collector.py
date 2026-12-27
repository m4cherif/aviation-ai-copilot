"""Turns tool outputs into identified evidence items."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from aviation_copilot.schemas import (
    Chart,
    Citation,
    DataKind,
    Evidence,
    Metric,
    Table,
    ToolOutput,
)
from aviation_copilot.tools.knowledge_tools import KnowledgeOutput

EXCERPT_CHARS = 600


@dataclass
class EvidenceLedger:
    """Evidence of one request. Ids are E1, E2, ... in order of retrieval."""

    items: list[Evidence] = field(default_factory=list)
    outputs: dict[str, ToolOutput] = field(default_factory=dict)
    """Tool output per evidence id. Knowledge passages are stored in the evidence itself."""
    limitations: list[str] = field(default_factory=list)

    def add(self, tool: str, arguments: dict[str, Any], output: ToolOutput) -> list[str]:
        """Register an output and return its evidence ids. Repeated passages are reused."""
        self.limitations += output.limitations
        if output.no_data:
            return []
        if isinstance(output, KnowledgeOutput):
            ids = []
            known = {e.passage.chunk_id: e.id for e in self.items if e.passage}
            for passage in output.passages:
                if passage.chunk_id not in known:
                    self.items.append(
                        Evidence(
                            id=f"E{len(self.items) + 1}",
                            kind="knowledge",
                            title=f"{passage.title} › {passage.section}",
                            summary=passage.text[:200],
                            tool=tool,
                            arguments=arguments,
                            provenance=output.provenance,
                            passage=passage,
                        )
                    )
                    known[passage.chunk_id] = self.items[-1].id
                ids.append(known[passage.chunk_id])
            return ids
        evidence_id = f"E{len(self.items) + 1}"
        optimization = any(p.kind == DataKind.OPTIMIZATION_RESULT for p in output.provenance)
        self.items.append(
            Evidence(
                id=evidence_id,
                kind="optimization_result" if optimization else "tool_result",
                title=output.summary,
                summary=" ".join(output.findings[:3]) or output.summary,
                tool=tool,
                arguments=arguments,
                provenance=output.provenance,
            )
        )
        self.outputs[evidence_id] = output
        return [evidence_id]

    @property
    def ids(self) -> set[str]:
        return {e.id for e in self.items}

    def metrics(self) -> list[Metric]:
        return [
            m.model_copy(update={"evidence_id": i})
            for i, o in self.outputs.items()
            for m in o.metrics
        ]

    def tables(self) -> list[Table]:
        return [
            t.model_copy(update={"evidence_id": i, "id": f"{i}-{t.id}"})
            for i, o in self.outputs.items()
            for t in o.tables
        ]

    def charts(self) -> list[Chart]:
        return [
            c.model_copy(update={"evidence_id": i, "id": f"{i}-{c.id}"})
            for i, o in self.outputs.items()
            for c in o.charts
        ]

    def citations(self, used: set[str]) -> list[Citation]:
        return [
            Citation(
                evidence_id=e.id,
                document_id=e.passage.document_id,
                chunk_id=e.passage.chunk_id,
                title=e.passage.title,
                section=e.passage.section,
                source=e.passage.source,
                license=e.passage.license,
                excerpt=e.passage.text[:EXCERPT_CHARS],
                similarity=e.passage.similarity,
            )
            for e in self.items
            if e.passage and e.id in used
        ]
