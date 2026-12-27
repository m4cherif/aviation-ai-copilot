# Aviation AI Copilot

**Intelligent Aviation Analytics and Operational Decision Support**

Ask a question about flight delays, an optimization scenario or an aviation concept. An agent selects analytical tools, runs them on real data, and answers with figures you can trace to their source. If the data cannot support an answer, it says so.

![Comparison of two airports with evidence, chart and table](docs/images/copilot.png)

> Research prototype. Not certified for flight, dispatch, air traffic or maintenance decisions. No airline, airport or authority endorses it.

## Status

| Area | State |
|---|---|
| Offline analytical mode | Complete and evaluated |
| Static demo | Complete; works without a backend |
| Live LLM mode | Implemented and tested with **mocked** model responses only. No commercial model has been called. |
| Optimization results | 16 scenarios imported, not rerun |

## What it does

- **Agent workflow** in LangGraph with nine steps, bounded loops and a repair step.
- **17 typed tools** for flight analytics, optimization results, document search and reports.
- **Retrieval** over 18 documents with citations, a similarity threshold and an "insufficient evidence" result.
- **Validation** of every answer: references, figures, units, charts and solver wording.
- **Seven pages**: Copilot, Data Explorer, Optimization Intelligence, Knowledge Base, Reports, Agent Studio, Methodology.
- **Exports**: Markdown and JSON for answers and reports, CSV for tables, PDF through the browser's print dialog.

## Three modes

| Mode | Chooses tools | Writes the answer | Needs |
|---|---|---|---|
| Static demo | Recorded | Recorded | A web server |
| Offline analytical | Rules | Templates and quoted passages | Python |
| Live LLM | Model | Model, then the same checks | Python and a provider |

The interface always shows the active mode. The static demo has no question field, because it cannot process new questions.

## Architecture

```mermaid
flowchart LR
  UI[Next.js interface] -->|REST and SSE| API[FastAPI]
  UI -.->|static demo| REC[(Recorded responses)]
  API --> AG[LangGraph workflow]
  AG --> RT[Rules or LLM provider]
  AG --> TR[Tool registry]
  TR --> DB[(DuckDB, read-only)]
  TR --> KB[(FAISS and BM25)]
  TR --> OP[(Imported CP-SAT results)]
  TR --> EV[Evidence ledger]
  EV --> VA[Validation]
  VA --> API
  API -.->|optional, confirmed| SO[Optimization service]
```

Details: [architecture](docs/architecture.md) and [agent workflow](docs/agent-workflow.md).

## Quick start

You need Python 3.12 or later; check with `python --version`, because an older default version makes the installation fail. To run the interface you also need Node.js 20.19 or later. The Python environment takes a few gigabytes, mostly PyTorch.

**1. Backend**

```bash
git clone https://github.com/m4cherif/aviation-ai-copilot.git
cd aviation-ai-copilot
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]" -c constraints.txt
aviation-copilot serve           # http://127.0.0.1:8000, API docs at /docs
```

On Linux, add `--extra-index-url https://download.pytorch.org/whl/cpu` to avoid the CUDA build. The first start downloads the embedding model (about 90 MB) once. Without it, search falls back to keywords.

**2. Interface**

```bash
cd frontend
npm ci
npm run dev                      # http://localhost:3000, uses the backend above
```

**Static demo only**

```bash
cd frontend
npm ci && npm run build && npm run preview
```

`frontend/out` can be placed on any static host. Set `NEXT_PUBLIC_BASE_PATH` for a subfolder. To build an interface for a backend instead, set `NEXT_PUBLIC_API_URL`.

**One question on the command line**

```bash
aviation-copilot ask "Which routes have the highest average departure delay?"
```

## Live LLM mode

Copy `.env.example` to `.env` and set a provider:

| Provider | Settings |
|---|---|
| Anthropic | `LLM_PROVIDER=anthropic`, `LLM_MODEL`, `ANTHROPIC_API_KEY` |
| OpenAI | `LLM_PROVIDER=openai`, `LLM_MODEL`, `OPENAI_API_KEY` |
| Compatible or local server | `LLM_PROVIDER=openai_compatible`, `LLM_MODEL`, `LLM_BASE_URL` |

Questions, tool results and retrieved passages are then sent to that provider, and calls may cost money. Keys stay in the backend. If a call fails, the answer falls back to rules and templates and says so.

## Data

| Data | Kind | Size | Source and licence |
|---|---|---|---|
| Flights between ten US hubs, Nov 2025 to Oct 2026 | Historical | 471,722 flights | US DOT BTS on-time records, US government work |
| Hub schedule | Synthetic | 96 flight legs | [Optimization project](https://github.com/m4cherif/ai-flight-operations-optimization), MIT |
| CP-SAT benchmark | Imported results | 16 scenarios | Same project, MIT |
| Airport reference | Reference | 10 airports | [OurAirports](https://ourairports.com/data/), public domain |
| Knowledge base | Educational text | 18 documents, 92 passages | Written for this project, plus 2 MIT documents from the optimization project |

See [data provenance](docs/data-provenance.md) and [third-party terms](THIRD_PARTY_NOTICES.md).

## Optimization results

The copilot reads exported results; it does not contain the solver. Two rules apply everywhere:

- **Costs are hypothetical units.** They are never shown as money or savings.
- **FEASIBLE is not OPTIMAL.** Eight of the 16 results are proven optimal. The other eight are valid schedules with a remaining gap, and carry no guarantee of beating the baseline.

If `OPTIMIZATION_API_URL` points to a running optimization service, the Optimization page can start a single scenario after you confirm it.

![Baseline and optimized schedule](docs/images/optimization.png)

## Evaluation

There are three kinds of tests. Only the first produces scores.

| Kind of test | What runs | Result |
|---|---|---|
| Deterministic offline evaluation | Real tools, data and retrieval; rules and templates; **no language model** | Scores below |
| Mocked LLM integration tests | The live workflow with **scripted replies** instead of a model | Pass or fail in `pytest`; says nothing about answer quality |
| Live LLM evaluation | A real commercial or local model | **Not executed; no scores exist** |

`aviation-copilot evaluate` runs 67 questions through the offline workflow. Reference figures are computed separately with pandas.

**Deterministic offline evaluation**

| Check | Development | Holdout |
|---|---:|---:|
| All checks of a question passed | 51 / 51 | 12 / 16 |
| Tool routing | 51 / 51 | 12 / 16 |
| Figures correct | 41 / 41 | 6 / 8 |
| Citations valid | 39 / 39 | 11 / 11 |
| Every finding has evidence | 39 / 39 | 11 / 11 |

**Read the holdout column.** The rules were written while looking at the development questions, so that column is optimistic. The holdout questions were written afterwards. Their first run passed 11 of 16; one later safety fix brought it to 12. The four failures are misrouted or mislabelled questions, listed in Agent Studio.

| Document retrieval, 28 queries | Recall@1 | Recall@3 | Recall@5 | MRR |
|---|---:|---:|---:|---:|
| Hybrid (used) | 0.857 | 1.000 | 1.000 | 0.929 |
| Semantic only | 0.857 | 0.964 | 0.964 | 0.899 |
| Keyword only | 0.964 | 0.964 | 1.000 | 0.971 |

The queries come from the author of the documents, which favours keyword search. See [evaluation methodology](docs/evaluation-methodology.md).

## API

Interactive documentation is at `/docs`. The main endpoints:

| Endpoint | Purpose |
|---|---|
| `GET /health`, `GET /api/v1/status` | Health, mode, limits |
| `POST /api/v1/chat`, `POST /api/v1/chat/stream` | Answer, or progress events followed by the answer |
| `GET /api/v1/tools`, `/agent/graph`, `/agent/traces`, `/evaluations` | Agent details |
| `GET /api/v1/datasets`, `/flights`, `/flights/overview` | Data |
| `GET, POST, DELETE /api/v1/knowledge/documents`, `POST /knowledge/search` | Documents |
| `GET /api/v1/optimization/scenarios[/{id}]`, `POST …/{id}/run` | Scenarios, optional confirmed run |
| `POST /api/v1/reports?format=json\|markdown` | Reports |

## Security

The API has no authentication and listens only on the local machine. Do not expose it. The model never writes SQL, runs commands or chooses network addresses. See [security](docs/security.md).

## Development

```bash
ruff check backend scripts && ruff format --check backend scripts && mypy
pytest                                    # no network, no real model
aviation-copilot evaluate                 # rewrites evaluations/results
python scripts/compute_expected_values.py # reference figures
python scripts/export_demo.py             # demo data and openapi.json

cd frontend
npm run types && npm run typecheck && npm run lint && npm test && npm run build
```

```text
backend/aviation_copilot/  agent, analytics, api, evaluation, evidence, integrations,
                           memory, providers, reports, retrieval, tools
backend/tests/             tests with mocked models
data/                      flight sample, optimization results, knowledge documents
evaluations/               cases and results
frontend/                  Next.js interface and recorded demo
docs/                      documentation and screenshots
```

Python versions are pinned in `constraints.txt`, npm versions in `package-lock.json`.

## Limitations

- Ten US hubs and one year. The figures do not describe other airports or periods.
- No passenger, crew, aircraft or weather observations.
- Statistics are descriptive. Comparisons of airlines or airports are not adjusted for routes or season.
- The offline rules misread some unusual phrasing, as the holdout score shows.
- Validation catches wrong figures and references, not wrong reasoning.
- Sessions are kept in memory and end with the process.

## Possible next steps

Run and publish the live LLM evaluation; have an aviation expert review the knowledge base and an independent author write test questions; adjust comparisons for route and season.

## Documentation

[Architecture](docs/architecture.md) · [Agent workflow](docs/agent-workflow.md) · [Tool registry](docs/tool-registry.md) · [RAG methodology](docs/rag-methodology.md) · [Evaluation](docs/evaluation-methodology.md) · [Data provenance](docs/data-provenance.md) · [Security](docs/security.md)

## Licence and author

Code and documentation: [MIT](LICENSE). Data and dependencies keep their own terms, listed in [third-party notices](THIRD_PARTY_NOTICES.md).

Developed by [Mohamed Cherif](https://github.com/m4cherif).
