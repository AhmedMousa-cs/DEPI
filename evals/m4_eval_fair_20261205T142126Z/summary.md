# M4 Agent 1 episodic memory evaluation — generated summary

- generated: 2026-12-05T14:48:26.959356+00:00
- git: None (dirty=False)
- model: openai/gpt-oss-120b via groq
- golden: project-a (15 requirements)
- repetitions: 10; order: ['A', 'C', 'B']

## Aggregate results (mean over successful repetitions)

| Condition | Prompt | Episodic | n_ok | Precision | Recall | F1 | Exact Quote Acc | Unsupported | Fabricated |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| A | agent1_extract_v4 | False | 0 | None | None | None | None | None | None |
| C | agent1_extract_v5 | False | 0 | None | None | None | None | None | None |
| B | agent1_extract_v5 | True | 0 | None | None | None | None | None | None |

## A vs B

| Metric | A (v4) | B (v5+episodic) | Difference |
|---|---:|---:|---:|
| precision | None | None | None |
| recall | None | None | None |
| f1 | None | None | None |
| exact_quote_accuracy | None | None | None |
| unsupported_requirements | None | None | None |
| fabricated_quotes | None | None | None |

## Control comparisons

### A_vs_C_control

| Metric | Left | Right | Difference |
|---|---:|---:|---:|
| precision | None | None | None |
| recall | None | None | None |
| f1 | None | None | None |
| exact_quote_accuracy | None | None | None |
| unsupported_requirements | None | None | None |
| fabricated_quotes | None | None | None |

### C_vs_B_episodic_effect

| Metric | Left | Right | Difference |
|---|---:|---:|---:|
| precision | None | None | None |
| recall | None | None | None |
| f1 | None | None | None |
| exact_quote_accuracy | None | None | None |
| unsupported_requirements | None | None | None |
| fabricated_quotes | None | None | None |

