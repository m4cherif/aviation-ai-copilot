"""The LangGraph workflow.

    validate_input → classify_intent → plan_task → select_tool ⇄ execute_tool
        → aggregate_evidence → validate_evidence → generate_response ⇄ validate_response → END

Both backend modes run the same graph. Offline, rules plan the calls and templates write the
answer. Live, the model selects tools and drafts the answer, within the same limits and checks.
"""

from __future__ import annotations

import json
import logging
import operator
import time
from collections.abc import Callable
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from aviation_copilot.agent import prompts
from aviation_copilot.agent.entities import Catalog
from aviation_copilot.agent.router import SCOPE, Decision, Router
from aviation_copilot.agent.templates import Draft, compose
from aviation_copilot.config import Settings
from aviation_copilot.evidence.collector import EvidenceLedger
from aviation_copilot.evidence.validation import check_evidence, check_language, check_response
from aviation_copilot.memory import PlannedCall, SessionContext
from aviation_copilot.providers import (
    LLMProvider,
    LLMResult,
    Message,
    ProviderError,
    ToolCall,
    ToolDefinition,
)
from aviation_copilot.schemas import (
    Intent,
    NodeExecution,
    ResponseStatus,
    Statement,
    TokenUsage,
    ToolExecution,
    ValidationIssue,
)
from aviation_copilot.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


class AgentState(TypedDict, total=False):
    question: str
    context: SessionContext
    deadline: float
    use_llm: bool
    decision: Decision
    intent_source: str
    pending: list[ToolCall]
    current: ToolCall | None
    messages: list[Message]
    executions: Annotated[list[ToolExecution], operator.add]
    ledger: EvidenceLedger
    draft: Draft
    generator: str
    status: ResponseStatus
    issues: list[ValidationIssue]
    repairs: int
    usage: TokenUsage
    fallbacks: Annotated[list[str], operator.add]
    nodes: Annotated[list[NodeExecution], operator.add]


Update = dict[str, Any]

NODES = [
    ("validate_input", "Length and content checks; refuses injection and operational requests"),
    ("classify_intent", "Rules offline, structured model output in live mode"),
    ("plan_task", "Turns the intent into a bounded list of tool calls or model instructions"),
    ("select_tool", "Takes the next planned call, or asks the model for the next one"),
    ("execute_tool", "Runs one allowlisted tool with validated arguments"),
    ("aggregate_evidence", "Assigns ids and decides whether evidence was found"),
    ("validate_evidence", "Checks provenance, units, tables and charts"),
    ("generate_response", "Template offline, model draft in live mode"),
    ("validate_response", "Checks citations, figures and wording; may request a repair"),
]
EDGES = [
    ("START", "validate_input", ""),
    ("validate_input", "classify_intent", "accepted"),
    ("validate_input", "generate_response", "refused"),
    ("classify_intent", "plan_task", "analysis needed"),
    ("classify_intent", "generate_response", "clarify or refuse"),
    ("plan_task", "select_tool", ""),
    ("select_tool", "execute_tool", "call available"),
    ("select_tool", "aggregate_evidence", "done or limit reached"),
    ("execute_tool", "select_tool", "loop"),
    ("aggregate_evidence", "validate_evidence", ""),
    ("validate_evidence", "generate_response", ""),
    ("generate_response", "validate_response", ""),
    ("validate_response", "generate_response", "repair"),
    ("validate_response", "END", "accepted or partial"),
]


class LimitReachedError(RuntimeError):
    """A configured execution limit prevents another model call."""


class AgentGraph:
    def __init__(
        self,
        settings: Settings,
        registry: ToolRegistry,
        catalog: Catalog,
        provider: LLMProvider | None = None,
    ):
        self._settings = settings
        self._registry = registry
        self._catalog = catalog
        self._provider = provider
        self.router = Router(catalog)
        self._tools = [
            ToolDefinition(t.name, t.description, t.input_schema()) for t in registry.tools
        ]
        self.graph = self._compile()

    def _compile(self) -> CompiledStateGraph[Any, Any, Any, Any]:
        graph = StateGraph(AgentState)
        for name, _ in NODES:
            node: Any = self._timed(name, getattr(self, f"_{name}"))
            graph.add_node(name, node)
        graph.add_edge(START, "validate_input")
        graph.add_conditional_edges(
            "validate_input",
            lambda s: "generate_response" if "decision" in s else "classify_intent",
            ["generate_response", "classify_intent"],
        )
        graph.add_conditional_edges(
            "classify_intent",
            lambda s: "generate_response" if s["decision"].reason else "plan_task",
            ["generate_response", "plan_task"],
        )
        graph.add_edge("plan_task", "select_tool")
        graph.add_conditional_edges(
            "select_tool",
            lambda s: "execute_tool" if s["current"] else "aggregate_evidence",
            ["execute_tool", "aggregate_evidence"],
        )
        graph.add_edge("execute_tool", "select_tool")
        graph.add_edge("aggregate_evidence", "validate_evidence")
        graph.add_edge("validate_evidence", "generate_response")
        graph.add_edge("generate_response", "validate_response")
        graph.add_conditional_edges(
            "validate_response",
            lambda s: "generate_response" if s["status"] == "error" else END,
            ["generate_response", END],
        )
        return graph.compile()

    @staticmethod
    def _timed(
        name: str, function: Callable[[AgentState], tuple[Update, str | None]]
    ) -> Callable[[AgentState], Update]:
        def run(state: AgentState) -> Update:
            started = time.perf_counter()
            update, detail = function(state)
            duration = round((time.perf_counter() - started) * 1000, 2)
            return {
                **update,
                "nodes": [NodeExecution(node=name, duration_ms=duration, detail=detail)],
            }

        return run

    def initial_state(self, question: str, context: SessionContext) -> AgentState:
        return AgentState(
            question=question,
            context=context,
            deadline=time.monotonic() + self._settings.max_execution_seconds,
            use_llm=self._provider is not None,
            intent_source="rules",
            pending=[],
            current=None,
            messages=[],
            executions=[],
            ledger=EvidenceLedger(),
            generator="template",
            issues=[],
            repairs=0,
            usage=TokenUsage(),
            fallbacks=[],
            nodes=[],
        )

    # ---- model access --------------------------------------------------------------------

    def _generate(
        self, state: AgentState, system: str, messages: list[Message], **kw: Any
    ) -> LLMResult:
        """One model call within the call and time limits. Usage is added to the state."""
        assert self._provider is not None
        usage = state["usage"]
        remaining = state["deadline"] - time.monotonic()
        if usage.llm_calls >= self._settings.max_llm_calls:
            raise LimitReachedError("The limit of model calls is reached")
        if remaining <= 1:
            raise LimitReachedError("The time limit is reached")
        usage.llm_calls += 1
        result = self._provider.generate(
            system,
            messages,
            timeout=min(remaining, self._settings.llm_timeout_seconds),
            **kw,
        )
        usage.input_tokens += result.input_tokens
        usage.output_tokens += result.output_tokens
        return result

    # ---- nodes ---------------------------------------------------------------------------

    def _validate_input(self, state: AgentState) -> tuple[Update, str | None]:
        question = state["question"].strip()
        if len(question) < 2 or len(question) > self._settings.max_question_chars:
            message = f"Questions need 2 to {self._settings.max_question_chars:,} characters."
            decision = Decision(intent=Intent.CLARIFICATION, reason="ambiguous", message=message)
            return {"decision": decision}, "invalid length"
        if decision_or_none := self.router.guard(question):
            return {"decision": decision_or_none}, decision_or_none.reason
        return {"question": question}, "accepted"

    def _classify_intent(self, state: AgentState) -> tuple[Update, str | None]:
        question, context = state["question"], state["context"]
        if state["use_llm"]:
            prompt = f"{prompts.history_text(context)}Question: {question}"
            try:
                output = self._generate(
                    state,
                    prompts.intent_system(self._catalog),
                    [Message("user", prompt)],
                    output_schema=prompts.IntentOutput,
                ).parse(prompts.IntentOutput)
            except (ProviderError, LimitReachedError) as error:
                logger.warning("Intent classification fell back to rules: %s", error)
                decision = self.router.decide(question, context)
                return {
                    "decision": decision,
                    "use_llm": False,
                    "fallbacks": [f"Model unavailable ({error}). Rules and templates were used."],
                }, f"{decision.intent} (fallback)"
            intent = Intent(output.intent)
            decision = Decision(intent=intent, entities=self.router.extract(question).entities)
            if intent in (Intent.CLARIFICATION, Intent.UNSUPPORTED):
                default = "Please specify what you want to analyse."
                if intent == Intent.UNSUPPORTED:
                    default = f"This is outside the scope of the assistant. {SCOPE}"
                message = output.message.strip()[:500]
                if not message or check_language([message], state["ledger"]):
                    message = default
                decision.reason = "ambiguous" if intent == Intent.CLARIFICATION else "out_of_scope"
                decision.message = message
            return {"decision": decision, "intent_source": "llm"}, str(intent)
        decision = self.router.decide(question, context)
        return {"decision": decision}, str(decision.intent)

    def _plan_task(self, state: AgentState) -> tuple[Update, str | None]:
        if state["use_llm"]:
            prompt = (
                f"{prompts.history_text(state['context'])}Question: {state['question']}\n\n"
                f"Classified as: {state['decision'].intent}"
            )
            return {"messages": [Message("user", prompt)]}, "model selects tools"
        calls = state["decision"].calls
        pending = [ToolCall(f"plan-{i}", c.name, c.arguments) for i, c in enumerate(calls)]
        return {"pending": pending}, ", ".join(c.name for c in calls)

    def _select_tool(self, state: AgentState) -> tuple[Update, str | None]:
        pending = state["pending"]
        if len(state["executions"]) >= self._settings.max_tool_calls:
            skipped = (
                ["The limit of tool calls was reached."] if pending or state["use_llm"] else []
            )
            return {"current": None, "fallbacks": skipped}, "tool limit"
        if time.monotonic() > state["deadline"]:
            return {"current": None, "fallbacks": ["The time limit was reached."]}, "time limit"
        if pending:
            return {"current": pending[0], "pending": pending[1:]}, pending[0].name
        if not state["use_llm"]:
            return {"current": None}, "plan finished"
        messages = state["messages"]
        try:
            result = self._generate(
                state, prompts.tool_system(self._catalog), messages, tools=self._tools
            )
        except (ProviderError, LimitReachedError) as error:
            logger.warning("Tool selection stopped: %s", error)
            if state["executions"]:
                return {
                    "current": None,
                    "fallbacks": [f"Tool selection stopped early ({error})."],
                }, "stopped"
            # Nothing collected yet: continue with the deterministic plan.
            calls = self.router.decide(state["question"], state["context"]).calls
            planned = [ToolCall(f"plan-{i}", c.name, c.arguments) for i, c in enumerate(calls)]
            return {
                "use_llm": False,
                "current": planned[0] if planned else None,
                "pending": planned[1:],
                "fallbacks": [f"Model unavailable ({error}). Rules and templates were used."],
            }, "fallback plan"
        if not result.tool_calls:
            return {"current": None}, "model finished"
        reply = Message("assistant", result.text, tool_calls=result.tool_calls, raw=result.raw)
        first, *rest = result.tool_calls
        return {"current": first, "pending": rest, "messages": [*messages, reply]}, first.name

    def _execute_tool(self, state: AgentState) -> tuple[Update, str | None]:
        call = state["current"]
        assert call is not None
        ledger = state["ledger"]
        repeated = any(
            e.tool == call.name and e.arguments == call.arguments and e.status in ("ok", "no_data")
            for e in state["executions"]
        )
        if repeated:
            execution = ToolExecution(
                tool=call.name,
                arguments=call.arguments,
                status="rejected",
                duration_ms=0,
                message="Repeated call; the earlier result is still valid",
            )
            output = None
        else:
            execution, output = self._registry.execute(call.name, call.arguments)
        if output is not None:
            execution.evidence_ids = ledger.add(call.name, call.arguments, output)
        update: Update = {"executions": [execution], "ledger": ledger, "current": None}
        if state["use_llm"]:
            content = (
                json.dumps(prompts.output_payload(output), ensure_ascii=False)
                if output is not None
                else f"Error: {execution.message}"
            )
            update["messages"] = [
                *state["messages"],
                Message("tool", content, tool_call_id=call.id, is_error=output is None),
            ]
        return update, f"{call.name}: {execution.status}"

    def _aggregate_evidence(self, state: AgentState) -> tuple[Update, str | None]:
        ledger = state["ledger"]
        if state["decision"].fallback and not ledger.items:
            decision = state["decision"].model_copy(
                update={
                    "intent": Intent.UNSUPPORTED,
                    "reason": "out_of_scope",
                    "message": "I found no evidence for this question in the flight data, the "
                    f"optimization results or the knowledge base. {SCOPE}",
                }
            )
            return {"decision": decision}, "no evidence, out of scope"
        return {}, f"{len(ledger.items)} item(s)"

    def _validate_evidence(self, state: AgentState) -> tuple[Update, str | None]:
        issues = check_evidence(state["ledger"])
        return {"issues": issues}, f"{len(issues)} issue(s)"

    def _generate_response(self, state: AgentState) -> tuple[Update, str | None]:
        decision, ledger = state["decision"], state["ledger"]
        if decision.reason:
            status: ResponseStatus = "refused"
            if decision.intent == Intent.CLARIFICATION:
                status = "clarification"
            elif decision.reason == "missing_data":
                status = "insufficient_evidence"
            message = decision.message or SCOPE
            return {"draft": Draft(message, message.split(". ")[0]), "status": status}, status
        if not ledger.items:
            failed = [e for e in state["executions"] if e.message]
            reason = " ".join(f"{e.message}." for e in failed[:2] if e.status != "rejected")
            empty = " ".join(dict.fromkeys(ledger.limitations))
            message = "The available data does not contain enough evidence to answer this question."
            text = " ".join(p for p in (message, reason, empty) if p)
            draft = Draft(text, message)
            return {"draft": draft, "status": "insufficient_evidence"}, "insufficient_evidence"
        if state["use_llm"] and state["repairs"] <= self._settings.max_repair_attempts:
            prompt = f"Question: {state['question']}\n\n{prompts.evidence_text(ledger)}"
            if state["repairs"]:
                problems = "\n".join(f"- {i.message}" for i in state["issues"])
                prompt += (
                    f"\n\nYour previous draft:\n{state['draft'].answer}\n\nIt failed these checks. "
                    f"Correct them:\n{problems}"
                )
            try:
                output = self._generate(
                    state,
                    prompts.ANSWER_SYSTEM,
                    [Message("user", prompt)],
                    output_schema=prompts.DraftAnswer,
                ).parse(prompts.DraftAnswer)
                draft = Draft(
                    output.answer,
                    output.summary,
                    [Statement(**s.model_dump()) for s in output.findings],
                    [Statement(**s.model_dump()) for s in output.recommendations],
                    output.limitations,
                )
                return {"draft": draft, "generator": "llm", "status": "complete"}, "model draft"
            except (ProviderError, LimitReachedError) as error:
                logger.warning("Answer generation fell back to templates: %s", error)
                note = f"The model did not write a valid answer ({error}); a template was used."
        else:
            note = (
                "The model draft failed validation; a template answer from the evidence is shown."
            )
        draft = compose(state["question"], ledger, decision.assumptions)
        update: Update = {"draft": draft, "generator": "template", "status": "complete"}
        if state["use_llm"]:
            update |= {"use_llm": False, "status": "partial", "fallbacks": [note]}
        return update, "template"

    def _validate_response(self, state: AgentState) -> tuple[Update, str | None]:
        status, ledger, draft = state["status"], state["ledger"], state["draft"]
        if status not in ("complete", "partial"):
            return {}, "nothing to verify"
        issues = check_evidence(ledger) + check_response(
            draft.answer,
            draft.findings,
            draft.recommendations,
            ledger,
            [draft.summary, *draft.limitations] if state["generator"] == "llm" else [],
        )
        if any(i.severity == "error" for i in issues):
            if state["use_llm"]:
                # "error" is transient here: the graph returns to generate_response, which either
                # repairs the draft or, when the budget is used up, switches to a template.
                return {
                    "issues": issues,
                    "repairs": state["repairs"] + 1,
                    "status": "error",
                }, f"{len(issues)} issue(s), repair"
            return {"issues": issues, "status": "partial"}, f"{len(issues)} issue(s)"
        failed = [e for e in state["executions"] if e.status in ("error", "timeout")]
        if failed or (state["fallbacks"] and "limit" in " ".join(state["fallbacks"])):
            status = "partial"
        return {"issues": issues, "status": status}, "passed"

    def planned_calls(self, state: AgentState) -> list[PlannedCall]:
        """Successful calls, remembered for follow-up questions."""
        return [
            PlannedCall(name=e.tool, arguments=e.arguments)
            for e in state["executions"]
            if e.status == "ok"
        ]
