"""Command line entry point."""

from __future__ import annotations

import argparse
import logging
import sys

from aviation_copilot.config import PROJECT_ROOT, get_settings


def _serve() -> int:
    import uvicorn

    from aviation_copilot.api.main import create_app

    settings = get_settings()
    if settings.api_host not in ("127.0.0.1", "localhost", "::1"):
        logging.warning("The API has no authentication. Do not expose it to untrusted networks.")
    uvicorn.run(create_app(settings), host=settings.api_host, port=settings.api_port)
    return 0


def _ask(question: str) -> int:
    from aviation_copilot.agent.service import Copilot

    response = Copilot(get_settings()).ask(question)
    metadata = response.execution_metadata
    print(response.answer)
    for limitation in response.limitations:
        print(f"* {limitation}")
    print(
        f"\n[mode={metadata.mode} generator={metadata.generator} status={metadata.status} "
        f"tools={','.join(e.tool for e in response.executed_tools) or '-'}]"
    )
    return 0


def _evaluate(live: bool, accept_cost: bool) -> int:
    from aviation_copilot.agent.service import Copilot
    from aviation_copilot.evaluation.runner import evaluate, load_cases, write_report

    settings = get_settings()
    if live:
        if settings.llm_provider == "none":
            print("Live evaluation not executed: no LLM provider is configured.")
            return 2
        if not accept_cost:
            print(
                "Live evaluation calls the configured model and may cost money. Add --accept-cost."
            )
            return 2
    else:
        settings = settings.model_copy(update={"llm_provider": "none"})
    cases, retrieval, expected = load_cases(PROJECT_ROOT / "evaluations" / "cases")
    report = evaluate(Copilot(settings), cases, retrieval, expected, print)
    paths = write_report(report, PROJECT_ROOT / "evaluations" / "results")
    print()
    for score in report.scores:
        print(
            f"{score.split:12} {score.name:20} {score.passed:4}/{score.total:<4} {score.rate:7.1%}"
        )
    for r in report.retrieval:
        print(
            f"retrieval {r.mode:9} R@1 {r.recall_at_1:.3f}  R@3 {r.recall_at_3:.3f}  "
            f"R@5 {r.recall_at_5:.3f}  MRR {r.mrr:.3f}"
        )
    print("Written:", *(p.relative_to(PROJECT_ROOT) for p in paths))
    return 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(prog="aviation-copilot", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("serve", help="start the API on the local machine")
    ask = commands.add_parser("ask", help="answer one question")
    ask.add_argument("question")
    evaluation = commands.add_parser("evaluate", help="run the evaluation cases")
    evaluation.add_argument("--live", action="store_true", help="use the configured LLM provider")
    evaluation.add_argument("--accept-cost", action="store_true", help="confirm paid model calls")
    args = parser.parse_args()
    if args.command == "serve":
        return _serve()
    if args.command == "ask":
        return _ask(args.question)
    return _evaluate(args.live, args.accept_cost)


if __name__ == "__main__":
    sys.exit(main())
