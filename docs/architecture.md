# Architecture

One Python process and one static web interface. There is no message queue, external database or second agent, because nothing here needs them.

| Component | Location | Role |
|---|---|---|
| Interface | `frontend/` | Seven pages. Types are generated from the API schema. |
| API | `api/` | Validation, limits, streaming, exports |
| Agent | `agent/` | Rules, prompts, templates and the LangGraph workflow |
| Tools | `tools/`, `reports/` | 17 typed, read-only functions |
| Data layer | `analytics/` | DuckDB database built from the bundled Parquet file |
| Retrieval | `retrieval/` | Chunking, embeddings, FAISS, BM25 |
| Optimization | `integrations/` | Imported results and an optional client |
| Evidence | `evidence/` | Evidence ids and deterministic checks |
| Providers | `providers/` | Anthropic, OpenAI and compatible servers |

## Design decisions

**Tools return data; text comes last.** Each tool returns a typed object with findings, metrics, tables, charts, limitations and provenance. Tables and charts in an answer are copied from tool results, never written by a model.

**The offline mode is the reference path.** It runs the same graph, tools and checks as the live mode. It can therefore be tested exactly, and it is the fallback when a provider fails.

**One response schema for all modes.** The static demo replays stored API responses, so the same components show all three modes.

**DuckDB is built once and opened read-only.** The file name contains a hash of its sources. Changed data leads to a new database.

**No token streaming.** An answer is validated before it is shown. The stream reports finished workflow steps instead.

**Official SDKs behind a small interface.** `LLMProvider.generate` covers text, tool calls and structured output. Both adapters report errors in the same categories.

## Resource use

Measured on the development machine (Windows 11, 12 logical CPUs, no GPU use):

| | |
|---|---|
| Start with existing caches | about 4 s |
| First knowledge question, which loads the embedding model | about 5.5 s |
| Memory after loading | about 655 MB |
| Offline answer | median 9 ms, 95th percentile 56 ms |

DuckDB and PyTorch use two threads each by default.
