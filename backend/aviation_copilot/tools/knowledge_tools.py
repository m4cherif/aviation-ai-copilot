"""Knowledge retrieval tool."""

from __future__ import annotations

from pydantic import Field

from aviation_copilot.retrieval.knowledge_base import KnowledgeBase, SearchMode
from aviation_copilot.schemas import Model, Passage, ToolOutput
from aviation_copilot.tools.registry import Tool, ToolInputError, ToolRegistry


class KnowledgeInput(Model):
    query: str = Field(min_length=3, max_length=500, description="Question or topic")
    top_k: int = Field(5, ge=1, le=10)
    category: str | None = Field(None, max_length=40, description="Restrict to one category")


class KnowledgeOutput(ToolOutput):
    passages: list[Passage]
    mode: SearchMode


def register_knowledge_tools(registry: ToolRegistry, knowledge: KnowledgeBase) -> None:
    def search(q: KnowledgeInput) -> KnowledgeOutput:
        if q.category is not None and q.category not in knowledge.categories:
            raise ToolInputError(f"Unknown category. Available: {', '.join(knowledge.categories)}")
        result = knowledge.search(q.query, q.top_k, q.category)
        passages = result.passages if result.sufficient else []
        if knowledge.semantic_available:
            # Drop fused results that neither resemble the query nor share its key terms.
            floor = knowledge.min_similarity * 0.8
            passages = [p for p in passages if (p.similarity or 0) >= floor]
        limitations = list(result.notes)
        if any(p.origin == "user" for p in passages):
            limitations.append(
                "Some passages come from user documents whose content is not verified."
            )
        limitations.append(
            "Knowledge documents are educational material, not official aviation guidance."
        )
        return KnowledgeOutput(
            summary=f"{len(passages)} relevant passages found."
            if passages
            else "The knowledge base has no sufficiently relevant passage.",
            limitations=limitations,
            provenance=[knowledge.provenance()],
            no_data=not passages,
            passages=passages,
            mode=result.mode,
        )

    registry.register(
        Tool(
            "search_aviation_knowledge",
            "Search educational documents on delay terminology, airline operations, rotations, gate "
            "allocation, disruption recovery, performance indicators, predictive and prescriptive "
            "analytics, constraint programming, CP-SAT, solver status and model limitations. "
            f"Categories: {', '.join(knowledge.categories)}.",
            "knowledge",
            KnowledgeInput,
            KnowledgeOutput,
            search,
        )
    )
