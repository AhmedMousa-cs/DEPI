# M4 Agent 1 episodic memory evaluation — generated summary

- generated: 2026-12-05T14:13:31.372776+00:00
- git: None (dirty=False)
- model: openai/gpt-oss-120b via groq
- golden: project-a (15 requirements)
- repetitions: 6; order: ['A', 'C', 'B']

## Aggregate results (mean over successful repetitions)

| Condition | Prompt | Episodic | n_ok | Precision | Recall | F1 | Exact Quote Acc | Unsupported | Fabricated |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| A | agent1_extract_v4 | False | 3 | 0.7052 | 0.9333 | 0.799 | 0.92 | 2 | 2 |
| C | agent1_extract_v5 | False | 4 | 0.7209 | 0.9333 | 0.8088 | 0.9423 | 1.5 | 1.5 |
| B | agent1_extract_v5 | True | 3 | 0.7404 | 0.9333 | 0.825 | 0.9545 | 1 | 1 |

## A vs B

| Metric | A (v4) | B (v5+episodic) | Difference |
|---|---:|---:|---:|
| precision | 0.7052 | 0.7404 | 0.0352 |
| recall | 0.9333 | 0.9333 | 0.0 |
| f1 | 0.799 | 0.825 | 0.026 |
| exact_quote_accuracy | 0.92 | 0.9545 | 0.0345 |
| unsupported_requirements | 2 | 1 | -1 |
| fabricated_quotes | 2 | 1 | -1 |

## Control comparisons

### A_vs_C_control

| Metric | Left | Right | Difference |
|---|---:|---:|---:|
| precision | 0.7052 | 0.7209 | 0.0157 |
| recall | 0.9333 | 0.9333 | 0.0 |
| f1 | 0.799 | 0.8088 | 0.0098 |
| exact_quote_accuracy | 0.92 | 0.9423 | 0.0223 |
| unsupported_requirements | 2 | 1.5 | -0.5 |
| fabricated_quotes | 2 | 1.5 | -0.5 |

### C_vs_B_episodic_effect

| Metric | Left | Right | Difference |
|---|---:|---:|---:|
| precision | 0.7209 | 0.7404 | 0.0195 |
| recall | 0.9333 | 0.9333 | 0.0 |
| f1 | 0.8088 | 0.825 | 0.0162 |
| exact_quote_accuracy | 0.9423 | 0.9545 | 0.0122 |
| unsupported_requirements | 1.5 | 1 | -0.5 |
| fabricated_quotes | 1.5 | 1 | -0.5 |

