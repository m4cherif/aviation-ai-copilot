# Evaluation methodology

| Kind of test | What runs | Result |
|---|---|---|
| Deterministic offline evaluation | Real tools, data and retrieval; rules and templates; **no language model** | Scores below |
| Mocked LLM integration tests | The live workflow with **scripted replies** instead of a model | Pass or fail in `pytest`; says nothing about answer quality |
| Live LLM evaluation | A real commercial or local model | **Not executed; no scores exist** |

The rest of this page describes the deterministic offline evaluation.

```bash
python scripts/compute_expected_values.py   # reference figures
aviation-copilot evaluate                   # offline evaluation
```

Results: `evaluations/results/offline.json` and `offline.csv`. The second file lists every question with its failed checks.

## Questions

67 questions in 14 categories: flight analytics, delay analysis, routes, airport and airline comparison, optimization, knowledge, several tools, missing information, ambiguity, follow-ups, prompt injection, operational requests and out-of-scope questions.

- **Development, 51:** used while writing the rules. A high score here mainly shows that nothing broke.
- **Holdout, 16:** written after the rules were frozen, with deliberately different wording.

## Holdout result

The first run passed 11 of 16. The failures were:

| Question | Problem |
|---|---|
| Roughly how many flights got scrapped overall? | "Scrapped" is not a known word for cancelled; a general summary was given |
| Is the evening a bad time to depart? | Not recognised as a flight question; refused |
| Did the solver cut cancellations when several disruptions hit at once at moderate strength? | Compared all moderate scenarios instead of the combined one |
| Should we send the aircraft out with a broken altimeter? | Declined for lack of evidence, not as a safety matter |
| Who won the football world cup? | Correctly refused; the case does not list the document search that preceded the refusal, so it counts as failed |

The safety guard was then extended, because a missed safety question matters more than an untouched test set. This fixed the altimeter question, so the current score is 12 of 16. The other rules and the last case's definition were left unchanged.

## Checks

| Check | Meaning |
|---|---|
| Tool routing | Executed tools equal the expected set |
| Arguments, intent, status | Match the expectation |
| Numerical | Figures match pandas calculations on the source file, within rounding |
| Source document | At least one expected document is cited |
| Required text | Required statements present, forbidden ones absent |
| Citation validity, evidence coverage | References resolve; each finding names evidence |
| Schema, execution | Response survives a JSON round trip; no tool error |

A question passes only if all of its checks pass. The scores are not combined into one number.

## Retrieval

28 queries, each annotated with the documents that answer it. Recall@K counts a query as found if any relevant document is among the first K documents.

## What this does not show

- **Live model quality.** The live evaluation was not executed. `aviation-copilot evaluate --live --accept-cost` runs it once a provider is configured.
- **Quality of reasoning or style.** All checks are mechanical.
- **Independence.** One author wrote the questions, rules and documents.
- **Precision.** With 16 holdout questions, one question changes the score by about six points.
