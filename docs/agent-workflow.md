# Agent workflow

```mermaid
flowchart TD
  S([Start]) --> A[validate_input]
  A -->|accepted| B[classify_intent]
  A -->|refused| H
  B -->|analysis needed| C[plan_task]
  B -->|clarify or refuse| H
  C --> D[select_tool]
  D -->|call available| E[execute_tool]
  E -->|loop| D
  D -->|done or limit reached| F[aggregate_evidence]
  F --> G[validate_evidence]
  G --> H[generate_response]
  H --> I[validate_response]
  I -->|repair| H
  I -->|accepted or partial| Z([End])
```

A test compares this structure, as shown in Agent Studio, with the compiled graph.

| Step | Offline | Live |
|---|---|---|
| validate_input | Length, injection and operational-request rules | Same |
| classify_intent | Rules in `agent/router.py` | Structured model output |
| plan_task | List of tool calls | Instructions for the model |
| select_tool | Next planned call | Model picks from the registry |
| execute_tool | Validated arguments, one tool | Same |
| generate_response | Template | Structured model draft |
| validate_response | Checks | Checks, then repair or template |

## Limits

| Setting | Default |
|---|---:|
| `MAX_TOOL_CALLS` | 6 |
| `MAX_LLM_CALLS` | 8 |
| `MAX_REPAIR_ATTEMPTS` | 1 |
| `MAX_GRAPH_STEPS` | 50 |
| `MAX_EXECUTION_SECONDS` | 120 |

An identical tool call is rejected instead of executed again.

## When something fails

- **Provider error before any tool ran:** rules and templates take over, with a note in the answer.
- **Provider error after tools ran:** the collected evidence is used.
- **Draft fails validation:** the model gets the list of problems once. If the second draft fails too, a template replaces it and the answer is marked partial.
- **Model refusal:** treated like a provider error. Anthropic's server-side fallback to another model is not used, because it would change the configured model silently.

## Follow-up questions

A session keeps up to ten turns, the named entities and the last tool calls. "What about Seattle?" repeats the previous analysis with Seattle added, and the answer states this reading. Sessions have random ids, expire after two hours and are never shared.

## Traces

Agent Studio shows step names, tool status, timing and token counts. Traces contain no questions, answers, session ids or model reasoning.
