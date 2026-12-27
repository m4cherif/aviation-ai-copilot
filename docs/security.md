# Security

This is a local research tool without user accounts. It is not designed to be reachable from a network.

## Boundaries

| Risk | Measure |
|---|---|
| Exposure | Listens on 127.0.0.1; foreign Host headers are rejected |
| Requests from other websites | Origin check on every changing request, in addition to CORS |
| SQL injection | Fixed statements, bound parameters, checked airport and airline codes |
| Database misuse | Read-only connection, no file or network access, locked configuration, timeout |
| Unwanted agent actions | Registered read-only tools with validated arguments; no shell, SQL or URL input |
| Endless loops, cost | Limits on tools, model calls, steps, time and repairs |
| Expensive solver runs | Only from the interface with confirmation; known scenarios and a time limit |
| Hostile documents | Size and type limits; instruction-like passages excluded; content is passed as data |
| Unsafe output | HTML and images in answers are not rendered; CSV cells cannot start a formula |
| Leaking keys | Keys are read only by the backend, masked in settings, never logged or returned |
| Leaking sessions | Random 128-bit ids, expiry, separate state; traces contain no content |

## Operational requests

Rules refuse questions that ask for flight, dispatch, clearance or airworthiness decisions before any tool or model runs. Patterns cannot cover every phrasing. The live prompts repeat the rule, and validation rejects directive wording. The system has no connection to operational systems.

## Remaining risks

- **No authentication.** Any program on the same machine can use the API, read its documents and trigger model calls.
- **Prompt injection cannot be excluded.** The design limits its effect: tools are read-only and figures are checked against evidence.
- **Live mode sends data to a provider.** This includes passages from documents you add.
- **API documentation page:** `/docs` loads its viewer from a public CDN. The interface itself makes no external requests.
- **PDF parsing** handles untrusted input. Add only files you trust.
- **Uploaded documents are shared** by all sessions of one backend.

## Reporting a problem

Open an issue at <https://github.com/m4cherif> without including secrets.
