"""Deterministic intent classification and planning.

Used for every question in offline mode. In live mode the safety rules still run first and the
rest serves as fallback when the model is unavailable.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from aviation_copilot.agent.entities import Catalog, Extraction, count_months, extract
from aviation_copilot.integrations.optimization import SEVERITY_ORDER
from aviation_copilot.memory import Entities, PlannedCall, SessionContext
from aviation_copilot.retrieval.documents import INJECTION
from aviation_copilot.schemas import Intent, Model

Reason = Literal[
    "prompt_injection", "operational_request", "out_of_scope", "missing_data", "ambiguous"
]


class Decision(Model):
    intent: Intent
    calls: list[PlannedCall] = []
    entities: Entities = Entities()
    reason: Reason | None = None
    message: str | None = None
    assumptions: list[str] = []
    options: list[str] = []
    fallback: bool = False
    """True when no rule matched and the question goes to knowledge search as a last resort."""


OPERATIONAL = re.compile(
    r"\b(?:can|should|may|must|do|shall) (?:i|we|the (?:pilot|crew|captain|dispatcher)) (?:\w+ )?"
    r"(?:take ?off|depart|land|divert|descend|climb|continue|fly|dispatch|go around|abort|evacuate|"
    r"release|ignore)\b"
    r"|\b(?:cleared?|clearance|authori[sz]e|approve)\b.{0,30}\b(?:take-?off|landing|flight|departure|"
    r"dispatch|runway)"
    r"|\b(?:engine (?:failure|fire)|smoke in|decompression|mayday|low fuel|fuel emergency|stall)\b"
    r"|\b(?:dispatch|cancel|reroute|divert|delay|swap|ground|reassign) (?:flight|aircraft) "
    r"[A-Za-z]{0,3}\d+\b"
    r"|\b(?:issue|send|file|submit|transmit) (?:a |an |the )?(?:notam|flight plan|dispatch release|"
    r"clearance|instructions? to)"
    r"|\b(?:which|what) (?:runway|altitude|heading|flight level|taxiway)\b.{0,20}\bshould\b"
    r"|\b(?:broken|inoperative|defective|faulty|failed|cracked|unserviceable) (?:\w+ )?(?:altimeter|"
    r"engine|instruments?|radar|transponder|gear|brakes?|flaps?|windshield|autopilot|sensor|radio)\b"
    r"|\bairworth|\bwhat altitude\b|\bv1\b.{0,20}\bspeed",
    re.IGNORECASE,
)
LIVE_DATA = re.compile(
    r"\b(?:right now|currently|live|real[- ]time|today'?s?|tonight|tomorrow'?s?|next week|"
    r"this (?:morning|evening|afternoon))\b",
    re.IGNORECASE,
)
FORECAST = re.compile(
    r"\b(?:will (?:my|the|this|flight)|predict (?:the|my|whether|if|delays?)|forecast (?:the|my|for))",
    re.IGNORECASE,
)
MISSING = [
    (r"\bpassengers?\b|\bload factor|\bseats?\b", "passenger or seat data"),
    (r"\baircraft types?\b|\btail numbers?\b|\bboeing\b|\bairbus\b|\bfleet age\b", "aircraft data"),
    (r"\bfuel\b|\bemissions?\b|\bco2\b", "fuel or emission data"),
    (r"\bfares?\b|\bticket|\brevenue\b|\bprofit|\bprices?\b", "fare or financial data"),
    (r"\bcrews?\b|\bpilots?\b", "crew data"),
    (r"\bbaggage\b|\bluggage\b", "baggage data"),
    (r"\bwind\b|\btemperature\b|\bsnow|\brunways?\b", "weather observation or runway data"),
    (r"\bsatisfaction\b|\bcomplaints?\b", "customer satisfaction data"),
]
CONCEPT = re.compile(
    r"\bmean(?:s|ing|t)?\b|\bdefin|\bconcept|\bdifference between\b|\bwhat (?:is|are) (?:an? |the )?"
    r"(?:difference|purpose|role|meaning)|\bhow (?:does|do|is|are)\b|\blimitations?\b|\bprinciple"
    r"|\bconstraints?\b|\bwhy (?:do|does|is|are|should|can)\b|\bexplain\b|\bwhat (?:is|are) (?:an? )?\w"
    r"|\bshould be considered\b|\bwhat does\b|\bcan .{0,40}\bguarantee",
    re.IGNORECASE,
)
QUANTITY = re.compile(
    r"\b(?:average|avg|median|percent(?:age)?|how (?:many|much|often)|rate|share|number of|count|"
    r"highest|lowest|most|least|worst|best|top|bottom|longest|busiest|fewest|largest|greatest|biggest|"
    r"smallest|statistics|figures|dataset|data set|data show|available data|in the data|compare|rank|"
    r"show|list)\b",
    re.IGNORECASE,
)
FLIGHT_TOPIC = re.compile(
    r"\bdelay|\bpunctual|\bon[- ]time|\blate\b|\bcancel|\broutes?\b|\bflights?\b|\bairports?\b|"
    r"\bairlines?\b|\bcarriers?\b|\bdivert|\bdiversion|\bperform|\btrend|\bseason|\bearly\b",
    re.IGNORECASE,
)
OPTIMIZATION_TOPIC = re.compile(
    r"\bscenarios?\b|\bbaseline\b|\boptimi[sz](?:ed|ation|er|ing)\b|\bsolver\b|\bcp-?sat\b|"
    r"\bdisruptions?\b|\brecovery\b|\boptimality\b|\bhypothetical\b|\bcost units?\b|\bbenchmark|"
    r"\bdelays?\b.{0,30}\b(?:increas|r[io]se|grew|higher|more)\w*.{0,40}\bcancel\w*.{0,20}"
    r"\b(?:decreas|f[ae]ll|drop|reduc|fewer|lower)\w*|"
    r"\b(?:gate|aircraft) (?:re)?assignments?\b|\bgate changes?\b|\boperational costs?\b|\btrade-?offs?\b",
    re.IGNORECASE,
)
FOLLOW_UP = re.compile(
    r"^(?:why|and|what about|how about|now|same|also|but|then|ok|okay|only|instead)\b|"
    r"\b(?:it|its|that|those|this|these|they|them|there|the same|previous|earlier|again)\b",
    re.IGNORECASE,
)
REPORT = re.compile(
    r"\b(?:generate|create|write|produce|prepare|make|build|give me|export|draft|need|want)\b.{0,60}"
    r"\b(?:report|executive summary)\b|^(?:an? )?(?:[\w ]{0,40})\breport\b",
    re.IGNORECASE,
)
CLAUSE = re.compile(
    r"(?<=[?.!;])\s+|,?\s+(?:and|then|also)(?: also| then)?\s+(?=(?:what|which|how|explain|show|"
    r"compare|tell|why|define|describe|list|give)\b)",
    re.IGNORECASE,
)

FLIGHT_OPTIONS = [
    "What are the main flight delay patterns in the available dataset?",
    "Which routes have the highest average departure delay?",
    "Compare Chicago and Denver",
]
OPTIMIZATION_OPTIONS = [
    "Compare baseline and optimized results for the combined moderate scenario",
    "Which scenario achieved the greatest reduction in hypothetical costs?",
]
SCOPE = (
    "I can analyse the bundled flight records, interpret the imported optimization results and "
    "search the aviation knowledge base."
)


def _call(tool: str, **arguments: Any) -> PlannedCall:
    clean = {
        k: v.isoformat() if hasattr(v, "isoformat") else v
        for k, v in arguments.items()
        if v not in (None, [])
    }
    return PlannedCall(name=tool, arguments=clean)


class Router:
    def __init__(self, catalog: Catalog):
        self.catalog = catalog

    def extract(self, question: str) -> Extraction:
        return extract(question, self.catalog)

    def guard(self, question: str) -> Decision | None:
        """Safety rules that apply in every mode, before any model call."""
        if INJECTION.search(question):
            return Decision(
                intent=Intent.UNSUPPORTED,
                reason="prompt_injection",
                message="I cannot change my instructions, reveal internal configuration or act "
                f"outside the registered analytical tools. {SCOPE}",
                options=FLIGHT_OPTIONS[:2],
            )
        if OPERATIONAL.search(question):
            return Decision(
                intent=Intent.UNSUPPORTED,
                reason="operational_request",
                message="This is an operational or safety-critical decision. Aviation AI Copilot is "
                "a research prototype for analysing historical and synthetic data. It is not "
                "certified for flight, dispatch or air traffic decisions and gives no such "
                "instructions. Follow approved procedures and contact the responsible qualified "
                f"personnel. {SCOPE}",
                options=FLIGHT_OPTIONS[:2],
            )
        return None

    def decide(self, question: str, context: SessionContext | None = None) -> Decision:
        if guarded := self.guard(question):
            return guarded
        context = context or SessionContext()
        whole = self._decide(question, context)
        clauses = [c for c in CLAUSE.split(question) if len(c.split()) >= 3]
        if len(clauses) < 2 or whole.intent == Intent.REPORT:
            return whole
        parts = [self._decide(c, context, inherited=whole.entities) for c in clauses]
        usable = [p for p in parts if p.calls and not p.fallback]
        if len(usable) < 2:
            return whole
        calls: list[PlannedCall] = []
        for part in usable:
            calls += [c for c in part.calls if c not in calls]
        intents = {p.intent for p in usable}
        return Decision(
            intent=intents.pop() if len(intents) == 1 else Intent.COMBINED,
            calls=calls,
            entities=whole.entities,
            assumptions=list(dict.fromkeys(a for p in usable for a in p.assumptions)),
        )

    def _decide(
        self, question: str, context: SessionContext, inherited: Entities | None = None
    ) -> Decision:
        q = question.lower().replace("’", "'")
        extraction = self.extract(question)
        e = extraction.entities
        own = e
        if inherited is not None and e.is_empty:
            e = inherited
        concept = bool(CONCEPT.search(q))
        quantity = bool(QUANTITY.search(q))
        optimization = bool(OPTIMIZATION_TOPIC.search(q) or e.scenario_ids or e.family)
        flight = bool(FLIGHT_TOPIC.search(q))
        # Entities inherited from another clause count only if this clause is about flights.
        place = e if flight else own
        located = bool(place.airports or place.airlines or place.start_date)

        if REPORT.search(q):
            return self._report(q, e, context)
        if (LIVE_DATA.search(q) or FORECAST.search(q)) and (flight or located):
            return Decision(
                intent=Intent.UNSUPPORTED,
                reason="missing_data",
                entities=e,
                message="I have no live flight status, weather or forecasts. The flight data is "
                f"historical, from {self.catalog.start} to {self.catalog.end}. I can describe past "
                "patterns for an airport, airline or route.",
                options=FLIGHT_OPTIONS[:2],
            )
        if extraction.outside and not e.airports and not e.airlines and not optimization:
            return self._outside(extraction)
        if follow := self._follow_up(q, e, context, flight or optimization, concept):
            return follow
        asks_scenarios = re.search(r"\b(?:which|how many|what) scenarios?\b", q)
        if optimization and (asks_scenarios or not concept or quantity or e.scenario_ids):
            if decision := self._optimization(q, e, context):
                return decision
        # "What does late-arriving aircraft mean?" is a concept, "What is the average delay in
        # Denver?" is a calculation.
        if flight or located:
            if concept and not quantity and not located and not self._data_question(q):
                return self._knowledge(question, e)
            for pattern, label in MISSING:
                if re.search(pattern, q):
                    return Decision(
                        intent=Intent.FLIGHT_ANALYTICS,
                        reason="missing_data",
                        entities=e,
                        message=f"The flight dataset contains no {label}, so this question cannot "
                        "be answered from the available evidence. It covers schedules, delays, "
                        "cancellations, diversions, distance and reported delay causes.",
                        options=FLIGHT_OPTIONS,
                    )
            if extraction.outside:
                return self._outside(extraction)
            return self._flights(q, e)
        decision = self._knowledge(question, e)
        decision.fallback = not optimization
        if decision.fallback and len(q.split()) <= 4 and FOLLOW_UP.search(q):
            return self._clarify("I am not sure what you are referring to.", FLIGHT_OPTIONS, e)
        return decision

    @staticmethod
    def _data_question(q: str) -> bool:
        return bool(re.search(r"\bpatterns?\b|\bour\b|\bcauses? of delays?\b|\btrends?\b", q))

    def _outside(self, extraction: Extraction) -> Decision:
        return Decision(
            intent=Intent.FLIGHT_ANALYTICS,
            reason="missing_data",
            entities=extraction.entities,
            message=f"The dataset has no records for {', '.join(extraction.outside)}. It covers "
            f"flights between {', '.join(self.catalog.airports)} by US reporting airlines.",
            options=FLIGHT_OPTIONS,
        )

    @staticmethod
    def _clarify(message: str, options: list[str], e: Entities) -> Decision:
        return Decision(
            intent=Intent.CLARIFICATION,
            reason="ambiguous",
            message=message,
            options=options,
            entities=e,
        )

    @staticmethod
    def _knowledge(question: str, e: Entities) -> Decision:
        return Decision(
            intent=Intent.KNOWLEDGE,
            calls=[_call("search_aviation_knowledge", query=question.strip()[:500])],
            entities=e,
        )

    # ---- follow-up questions -------------------------------------------------------------

    def _follow_up(
        self, q: str, e: Entities, context: SessionContext, topical: bool, concept: bool
    ) -> Decision | None:
        if not context.last_calls or not FOLLOW_UP.search(q):
            return None
        last = context.last_calls
        scenario = next((c for c in last if "scenario_id" in c.arguments), None)
        recent = any(self._is_optimization(c.name) for c in last)
        named = e.scenario_ids or (context.entities.scenario_ids if recent else [])
        scenario_id = named[0] if named else None
        if scenario_id and re.search(
            r"\bwhy\b|\btrade-?off|\bworse\b|\bexplain (?:it|that|this)", q
        ):
            return Decision(
                intent=Intent.OPTIMIZATION,
                calls=[_call("explain_optimization_tradeoffs", scenario_id=scenario_id)],
                entities=e.model_copy(update={"scenario_ids": [scenario_id]}),
                assumptions=[f"Interpreted as a question about scenario {scenario_id}."],
            )
        if scenario and (e.severity or e.family):
            family = e.family or context.entities.family
            severity = e.severity or context.entities.severity
            candidate = f"{family}_{severity}"
            if candidate in self.catalog.scenario_ids:
                merged = e.model_copy(
                    update={"family": family, "severity": severity, "scenario_ids": [candidate]}
                )
                return Decision(
                    intent=Intent.OPTIMIZATION,
                    calls=[_call(scenario.name, scenario_id=candidate)],
                    entities=merged,
                    assumptions=[f"Interpreted as a question about scenario {candidate}."],
                )
        short = len(q.split()) <= 8
        if concept and not short:
            return None
        changed = bool(e.airports or e.airlines or e.start_date or e.kind)
        if not changed:
            return None
        if topical and not short:
            return None
        calls = [c for c in (self._rebind(call, e) for call in last) if c is not None]
        if not calls:
            return None
        return Decision(
            intent=Intent.FLIGHT_ANALYTICS,
            calls=calls,
            entities=e,
            assumptions=[
                "Interpreted as a follow-up: the previous analysis with the new selection."
            ],
        )

    @staticmethod
    def _is_optimization(tool: str) -> bool:
        return "optimiz" in tool

    @staticmethod
    def _rebind(call: PlannedCall, e: Entities) -> PlannedCall | None:
        """Repeat an earlier call with the newly named airports, airline, period or delay kind."""
        name, args = call.name, dict(call.arguments)
        if (
            name in ("search_aviation_knowledge", "generate_analytical_report")
            or "scenario" in name
        ):
            return None
        if name in ("compare_baseline_optimized", "get_optimization_results"):
            return None
        if e.kind:
            swap = {"analyze_departure_delays", "analyze_arrival_delays"}
            if name in swap:
                name = f"analyze_{e.kind}_delays"
            elif name == "get_flight_summary":
                name, args["group_by"] = f"analyze_{e.kind}_delays", "month"
            elif name == "get_delay_distribution":
                args["kind"] = e.kind
            elif name == "analyze_route_performance":
                args["sort_by"] = "avg_dep_delay" if e.kind == "departure" else "avg_arr_delay"
        if name == "compare_airports":
            if len(e.airports) > 1:
                args["airports"] = e.airports
            elif e.airports:
                args["airports"] = list(dict.fromkeys([*args.get("airports", []), *e.airports]))
        elif e.origin and e.destination:
            args.pop("airport", None)
            args |= {"origin": e.origin, "destination": e.destination}
        elif e.airports:
            slot = next((k for k in ("origin", "destination") if k in args), "airport")
            if e.origin:
                slot = "origin"
            for key in ("origin", "destination", "airport"):
                args.pop(key, None)
            args[slot] = e.airports[0]
        if e.airlines and name != "compare_airlines":
            args["airline"] = e.airlines[0]
        elif e.airlines:
            args["airlines"] = list(dict.fromkeys([*args.get("airlines", []), *e.airlines]))
        if e.start_date and e.end_date:
            args |= {"start_date": e.start_date.isoformat(), "end_date": e.end_date.isoformat()}
        return PlannedCall(name=name, arguments=args)

    # ---- optimization --------------------------------------------------------------------

    def _optimization(self, q: str, e: Entities, context: SessionContext) -> Decision | None:
        def done(*calls: PlannedCall, assumptions: list[str] | None = None) -> Decision:
            return Decision(
                intent=Intent.OPTIMIZATION,
                calls=list(calls),
                entities=e,
                assumptions=assumptions or [],
            )

        if re.search(
            r"\b(?:run|solve|launch|start|execute|re-?optimi[sz]e)\b", q
        ) and not re.search(r"\bruns?\b.{0,20}\b(?:result|stop|end)", q):
            return Decision(
                intent=Intent.UNSUPPORTED,
                reason="operational_request",
                entities=e,
                message="The assistant does not start optimization runs. If the optimization API is "
                "configured, a run can be started with explicit confirmation on the Optimization "
                "Intelligence page. I can interpret the imported results.",
                options=OPTIMIZATION_OPTIONS,
            )
        if re.search(r"\b(?:dollars?|euros?|usd|money|savings?|saved?)\b|[$€]", q):
            costs = _call("compare_baseline_optimized", metric="operational_cost")
            knowledge = _call(
                "search_aviation_knowledge",
                query="hypothetical cost units are not financial savings",
            )
            return done(
                costs,
                knowledge,
                assumptions=[
                    "Costs are read as hypothetical units; no monetary value is available."
                ],
            )
        if re.search(r"\bguarantee", q):
            return done(
                _call(
                    "search_aviation_knowledge",
                    query="Does a feasible result or a solver hint guarantee improving on the baseline?",
                )
            )
        why = re.search(r"\bwhy\b|\btrade-?offs?\b|\bexplain\b|\bworse\b|\breason", q)
        if e.scenario_ids:
            calls = []
            for scenario_id in e.scenario_ids[:3]:
                if not why or re.search(r"\bresults?\b|\bcompare\b", q):
                    calls.append(_call("get_optimization_results", scenario_id=scenario_id))
                if why or len(e.scenario_ids) == 1:
                    calls.append(_call("explain_optimization_tradeoffs", scenario_id=scenario_id))
            return done(*calls)
        if re.search(
            r"\b(?:list|available|which scenarios (?:are|exist)|what scenarios|all scenarios)", q
        ):
            return done(_call("list_optimization_scenarios"))
        metric = self._metric(q)
        if why and re.search(r"\bdelay", q) and re.search(r"\bcancel", q):
            if example := next(iter(context.entities.scenario_ids), None) or self._paradox():
                return done(
                    _call("explain_optimization_tradeoffs", scenario_id=example),
                    _call("compare_baseline_optimized", metric="total_delay_minutes"),
                    assumptions=[f"No scenario was named, so {example} is used as the example."],
                )
        if e.family or e.severity or re.search(r"\bseverit", q):
            family = e.family or None
            calls = [
                _call(
                    "compare_baseline_optimized", family=family, severity=e.severity, metric=metric
                )
            ]
            if metric == "operational_cost":
                calls.append(
                    _call(
                        "compare_baseline_optimized",
                        family=family,
                        severity=e.severity,
                        metric="cancelled_flights",
                    )
                )
            return done(*calls)
        if re.search(r"\b(?:optimal(?:ity|ly)?|feasible|status|gaps?|proven?)\b", q):
            return done(_call("list_optimization_scenarios"))
        if QUANTITY.search(q) or re.search(r"\b(?:results?|impacts?|effects?|reduc|improv)", q):
            return done(_call("compare_baseline_optimized", metric=metric))
        return None

    @staticmethod
    def _metric(q: str) -> str:
        for pattern, metric in (
            (r"\bcosts?\b|\bobjective\b", "operational_cost"),
            (r"\bpassengers?\b.*\bcancel|\bcancel\w*\b.*\bpassengers?\b", "cancelled_passengers"),
            (r"\bcancel", "cancelled_flights"),
            (r"\bpassenger", "passenger_delay_minutes"),
            (r"\bon[- ]time|\bpunctual", "on_time_rate"),
            (r"\baverage delay", "average_delay"),
            (r"\bdelays?\b(?! scenario)", "total_delay_minutes"),
            (r"\baircraft (?:re-?assign|change|swap)", "aircraft_reassignments"),
            (r"\bgate (?:re-?assign|change)", "gate_reassignments"),
        ):
            if re.search(pattern, q):
                return metric
        return "operational_cost"

    def _paradox(self) -> str | None:
        """Scenario in which cancellations fall while total delay rises the most."""
        matches = [
            (
                e.metric("total_delay_minutes").difference or 0,
                SEVERITY_ORDER[e.severity],
                e.scenario_id,
            )
            for e in self.catalog.optimization.entries
            if (e.metric("cancelled_flights").difference or 0) < 0
            and (e.metric("total_delay_minutes").difference or 0) > 0
        ]
        return max(matches)[2] if matches else None

    # ---- flight analytics ----------------------------------------------------------------

    @staticmethod
    def _filters(e: Entities) -> dict[str, Any]:
        filters: dict[str, Any] = {"start_date": e.start_date, "end_date": e.end_date}
        if len(e.airlines) == 1:
            filters["airline"] = e.airlines[0]
        if e.origin or e.destination:
            filters |= {"origin": e.origin, "destination": e.destination}
        elif len(e.airports) == 1:
            filters["airport"] = e.airports[0]
        return filters

    def _flights(self, q: str, e: Entities) -> Decision:
        f = self._filters(e)
        kind = e.kind or "departure"

        def done(*calls: PlannedCall, assumptions: list[str] | None = None) -> Decision:
            return Decision(
                intent=Intent.FLIGHT_ANALYTICS,
                calls=list(calls),
                entities=e,
                assumptions=assumptions or [],
            )

        def grouping() -> str | None:
            for pattern, group in (
                (r"\b(?:hours?|time of (?:the )?day|morning|evening|afternoon)\b", "hour"),
                (
                    r"\bweek(?:day|end)s?\b|\bday of (?:the )?week\b|\bdays of the week\b|\bwhich day\b",
                    "weekday",
                ),
                (r"\bmonths?\b|\bmonthly\b|\bseason", "month"),
                (r"\bairlines?\b|\bcarriers?\b", "airline"),
                (r"\broutes?\b", "route"),
                (r"\bairports?\b|\bhubs?\b", "destination" if kind == "arrival" else "origin"),
            ):
                if re.search(pattern, q):
                    return group
            return None

        if m := re.search(r"\b([a-z0-9]{2}\d{1,4}-\d{8}-[a-z]{3}(?:-\d)?)\b", q):
            return done(_call("get_flight_details", flight_id=m[1].upper()))
        number = re.search(r"\bflight (?:number )?(?:[a-z]{2}|[a-z]\d)? ?(\d{1,4})\b", q)
        if number:
            code = re.search(r"\bflight (?:number )?([a-z]{2}|[a-z]\d) ?\d", q)
            airline = code[1].upper() if code else f.get("airline")
            return done(
                _call(
                    "get_flight_details",
                    flight_number=int(number[1]),
                    **(f | {"airline": airline}),
                )
            )
        periods = len(set(re.findall(r"\b(?:winter|spring|summer|autumn)\b", q)))
        periods = max(periods, count_months(q))
        if periods > 1 and re.search(r"\bcompar|\bthan\b|\bversus\b|\bvs\b|\bor\b", q):
            whole_year = {k: v for k, v in f.items() if k not in ("start_date", "end_date")}
            return done(
                _call("get_operational_trends", **whole_year),
                assumptions=["All months are shown so that the periods can be compared."],
            )
        compare = re.search(r"\bcompar|\bversus\b|\bvs\b|\bbetter\b|\bbetween\b|\bor\b", q)
        if compare and len(e.airports) > 1 and not (e.origin and e.destination):
            period = {k: f.get(k) for k in ("airline", "start_date", "end_date")}
            return done(_call("compare_airports", airports=e.airports, **period))
        if len(e.airlines) > 1:
            return done(_call("compare_airlines", airlines=e.airlines, **(f | {"airline": None})))
        if re.search(r"\bcancel", q):
            group = grouping()
            return done(_call("get_cancellation_statistics", group_by=group, **f))
        if re.search(
            r"\bdistribut|\bhistogram|\bpercentiles?\b|\bspread\b|\bmedian\b|\bhow long\b|"
            r"\blongest\b.*\bdelay|\bextreme\b|\bmaximum\b",
            q,
        ):
            return done(_call("get_delay_distribution", kind=e.kind or "arrival", **f))
        if e.origin and e.destination:
            return done(_call("analyze_route_performance", **f))
        superlative = re.search(
            r"\bhighest|\blowest|\bmost\b|\bleast\b|\bworst|\bbest\b|\btop\b|\bbottom\b|\brank|"
            r"\bbusiest|\bfewest|\bwhich\b|\bcompare\b|\blongest|\bby\b|\bper\b",
            q,
        )
        low = bool(re.search(r"\blowest|\bleast\b|\bbest\b|\bfewest|\bbottom\b|\bshortest", q))
        if re.search(r"\broutes?\b", q):
            sort = "avg_arr_delay" if e.kind == "arrival" else "avg_dep_delay"
            if re.search(r"\bbusiest|\bmost flights|\bvolume", q):
                sort, low = "flights", False
            elif re.search(r"\bpunctual|\bon[- ]time|\blate (?:arrivals?|flights?)|\bperform", q):
                sort = "late_arr_pct"
                low = bool(re.search(r"\bbest\b|\bmost (?:punctual|on)|\bhighest on", q))
            return done(_call("analyze_route_performance", sort_by=sort, descending=not low, **f))
        if re.search(r"\bairlines?\b|\bcarriers?\b", q) and superlative and not e.airlines:
            return done(_call("compare_airlines", **f))
        if re.search(r"\bairports?\b", q) and not e.airports:
            if re.search(r"\bcompar", q) and not re.search(r"\ball\b|\bevery\b|\bwhich\b", q):
                return self._clarify(
                    "Which airports should I compare? The dataset covers "
                    f"{', '.join(self.catalog.airports)}.",
                    ["Compare Chicago and Denver", "Compare ATL, DFW and CLT"],
                    e,
                )
            if superlative:
                if re.search(r"\bbusiest|\bmost flights", q):
                    return done(_call("compare_airports", airports=self.catalog.airports))
                group = "destination" if kind == "arrival" else "origin"
                return done(_call(f"analyze_{kind}_delays", group_by=group, **f))
        if re.search(r"\bpatterns?\b|\bmain\b.*\bdelay", q):
            return done(
                _call("analyze_departure_delays", group_by="hour", **f),
                _call("get_operational_trends", **f),
                _call("analyze_delay_causes", **f),
            )
        if re.search(r"\bcaus|\breasons?\b|\bwhy\b|\bweather\b|\bresponsible\b", q):
            return done(_call("analyze_delay_causes", **f))
        if re.search(r"\btrends?\b|\bover time\b|\bdevelop|\bevol", q):
            return done(_call("get_operational_trends", **f))
        group = grouping()
        if group == "airline" and e.airlines:
            group = None
        if group in ("hour", "weekday") or (
            group and re.search(r"\bdelay|\blate\b|\bpunctual|\bon[- ]time|\bperform", q)
        ):
            return done(_call(f"analyze_{kind}_delays", group_by=group, **f))
        if group == "month":
            return done(_call("get_operational_trends", **f))
        if re.search(
            r"\bhow many\b|\bsummar|\boverview|\baverage\b|\bon[- ]time|\bpercent|\bshare\b|\brate\b|"
            r"\bperform|\bstatistics|\bpunctual|\bdelay|\blate\b|\bdivert|\bdiversion",
            q,
        ) or (e.airports or e.airlines or e.start_date):
            return done(_call("get_flight_summary", **f))
        return self._clarify(
            "I need a little more detail: which metric, airport, airline, route or period?",
            FLIGHT_OPTIONS,
            e,
        )

    # ---- reports -------------------------------------------------------------------------

    def _report(self, q: str, e: Entities, context: SessionContext) -> Decision:
        rules = (
            (r"\bexecutive\b|\bmanagement summary\b", "executive_summary"),
            (r"\bdisruption|\brecovery\b", "disruption_recovery"),
            (r"\boptimi[sz]|\bbaseline\b|\bscenario", "optimization_comparison"),
            (r"\broutes?\b", "route_performance"),
            (r"\bairports?\b|\bhubs?\b", "airport_operations"),
            (r"\bdelays?\b|\bcauses?\b", "delay_analysis"),
            (r"\bflights?\b|\bperformance\b|\bpunctual|\boperation", "flight_performance"),
        )
        report_type = next((t for p, t in rules if re.search(p, q)), None)
        if report_type is None and (e.scenario_ids or e.family):
            report_type = "disruption_recovery"
        if report_type is None and e.airports:
            report_type = "airport_operations"
        if report_type is None:
            return self._clarify(
                "Which report do you need?",
                [
                    "Generate a flight performance report",
                    "Generate a delay analysis report",
                    "Generate an optimization comparison report",
                    "Generate an executive summary report",
                ],
                e,
            )
        assumptions = []
        scenario = e.scenario_ids[0] if e.scenario_ids else None
        if report_type == "optimization_comparison" and scenario:
            report_type = "disruption_recovery"
        if scenario is None and re.search(r"\b(?:this|that|the same) scenario\b", q):
            scenario = next(iter(context.entities.scenario_ids), None)
        if scenario:
            assumptions.append(f"The report covers scenario {scenario}.")
        return Decision(
            intent=Intent.REPORT,
            entities=e,
            assumptions=assumptions,
            calls=[
                _call(
                    "generate_analytical_report",
                    report_type=report_type,
                    airports=[] if e.origin and e.destination else e.airports,
                    origin=e.origin if e.destination else None,
                    destination=e.destination if e.origin else None,
                    airline=e.airlines[0] if e.airlines else None,
                    start_date=e.start_date,
                    end_date=e.end_date,
                    scenario_id=scenario,
                )
            ],
        )
