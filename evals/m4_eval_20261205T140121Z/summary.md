# M4 Agent 1 episodic memory evaluation — generated summary

- generated: 2026-12-05T14:05:46.252935+00:00
- git: None (dirty=False)
- model: openai/gpt-oss-120b via groq
- golden: project-a (15 requirements)
- repetitions: 2; order: ['A', 'C', 'B']

## Aggregate results (mean over successful repetitions)

| Condition | Prompt | Episodic | n_ok | Precision | Recall | F1 | Exact Quote Acc | Unsupported | Fabricated |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| A | agent1_extract_v4 | False | 2 | 0.6689 | 0.9333 | 0.7742 | 0.88 | 3 | 3 |
| C | agent1_extract_v5 | False | 2 | 0.654 | 0.9333 | 0.761 | 0.8703 | 3.5 | 3.5 |
| B | agent1_extract_v5 | True | 2 | 0.7356 | 0.9333 | 0.8217 | 0.9318 | 1.5 | 1.5 |

## A vs B

| Metric | A (v4) | B (v5+episodic) | Difference |
|---|---:|---:|---:|
| precision | 0.6689 | 0.7356 | 0.0667 |
| recall | 0.9333 | 0.9333 | 0.0 |
| f1 | 0.7742 | 0.8217 | 0.0475 |
| exact_quote_accuracy | 0.88 | 0.9318 | 0.0518 |
| unsupported_requirements | 3 | 1.5 | -1.5 |
| fabricated_quotes | 3 | 1.5 | -1.5 |

## Control comparisons

### A_vs_C_control

| Metric | Left | Right | Difference |
|---|---:|---:|---:|
| precision | 0.6689 | 0.654 | -0.0149 |
| recall | 0.9333 | 0.9333 | 0.0 |
| f1 | 0.7742 | 0.761 | -0.0132 |
| exact_quote_accuracy | 0.88 | 0.8703 | -0.0097 |
| unsupported_requirements | 3 | 3.5 | 0.5 |
| fabricated_quotes | 3 | 3.5 | 0.5 |

### C_vs_B_episodic_effect

| Metric | Left | Right | Difference |
|---|---:|---:|---:|
| precision | 0.654 | 0.7356 | 0.0816 |
| recall | 0.9333 | 0.9333 | 0.0 |
| f1 | 0.761 | 0.8217 | 0.0607 |
| exact_quote_accuracy | 0.8703 | 0.9318 | 0.0615 |
| unsupported_requirements | 3.5 | 1.5 | -2.0 |
| fabricated_quotes | 3.5 | 1.5 | -2.0 |

