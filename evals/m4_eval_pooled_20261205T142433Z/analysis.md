# M4 Agent-1 episodic evaluation — pooled diagnostics

- raw run files: 24 (16 ok, 8 failed)
- batches pooled: batch1=/repo/evals/m4_eval_20261205T140121Z/raw, batch2=/repo/evals/m4_eval_20261205T141308Z/raw
- unsupported quote kinds (flags are not mutually exclusive): `elided` = contains an ellipsis; `prefixed` = starts with a speaker label like 'Patient:'; `paraphrase` = similarity >= 0.5 to a source; `fabricated` = none of the above and no close match.

## Per-condition summary

| Condition | n ok | Distinct outputs | Items (min-max) | Precision | Recall | F1 | Quote Acc | Unsupported | Elided | Prefixed | Paraphrase | Fabricated |
|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A (v4, no episodic (baseline)) | 5 | 5 | 18-25 | 0.6907 | 0.9333 | 0.7891 | 0.904 | 2.4 | 6 | 12 | 0 | 0 |
| B (v5, episodic (verbatim examples)) | 5 | 5 | 19-22 | 0.7385 | 0.9333 | 0.8237 | 0.9454 | 1.2 | 6 | 6 | 0 | 0 |
| C (v5, no episodic (prompt-text control)) | 6 | 6 | 18-27 | 0.6986 | 0.9333 | 0.7929 | 0.9183 | 2.1667 | 13 | 13 | 0 | 0 |

## 95% bootstrap CIs

| Condition | Metric | Mean | stdev | 95% CI | min-max |
|---|---|---:|---:|---|---|
| A | precision | 0.6907 | 0.1067 | [0.6036, 0.7778] | 0.56-0.7778 |
| A | f1 | 0.7891 | 0.0727 | [0.7297, 0.8485] | 0.7-0.8485 |
| A | exact_quote_accuracy | 0.904 | 0.1176 | [0.808, 1.0] | 0.76-1.0 |
| B | precision | 0.7385 | 0.0485 | [0.6954, 0.7816] | 0.6818-0.7895 |
| B | f1 | 0.8237 | 0.0304 | [0.7967, 0.8507] | 0.788-0.8554 |
| B | exact_quote_accuracy | 0.9454 | 0.0668 | [0.8909, 1.0] | 0.8636-1.0 |
| C | precision | 0.6986 | 0.1205 | [0.6083, 0.7856] | 0.5185-0.7895 |
| C | f1 | 0.7929 | 0.0837 | [0.7299, 0.8531] | 0.6666-0.8554 |
| C | exact_quote_accuracy | 0.9183 | 0.1158 | [0.8319, 1.0] | 0.7407-1.0 |

## Pairwise difference (right - left) with 95% CI

### A_vs_B

| Metric | Left | Right | Difference | 95% CI |
|---|---:|---:|---:|---|
| precision | 0.6907 | 0.7385 | 0.0478 | [-0.0529, 0.1565] |
| recall | 0.9333 | 0.9333 | 0.0 | [0.0, 0.0] |
| f1 | 0.7891 | 0.8237 | 0.0346 | [-0.0308, 0.1075] |
| exact_quote_accuracy | 0.904 | 0.9454 | 0.0414 | [-0.0818, 0.1647] |
| unsupported_requirements | 2.4 | 1.2 | -1.2 | [-4.2, 1.8] |
| fabricated_quotes | 2.4 | 1.2 | -1.2 | [-4.2, 1.8] |
| copied_from_episodic | 0 | 0.2 | 0.2 | [0.0, 0.6] |
| adjusted_precision | 0.6907 | 0.6893 | -0.0014 | [-0.1012, 0.0984] |

### A_vs_C

| Metric | Left | Right | Difference | 95% CI |
|---|---:|---:|---:|---|
| precision | 0.6907 | 0.6986 | 0.0079 | [-0.1226, 0.1385] |
| recall | 0.9333 | 0.9333 | 0.0 | [0.0, 0.0] |
| f1 | 0.7891 | 0.7929 | 0.0038 | [-0.0861, 0.0935] |
| exact_quote_accuracy | 0.904 | 0.9183 | 0.0143 | [-0.1202, 0.1488] |
| unsupported_requirements | 2.4 | 2.1667 | -0.2333 | [-3.6333, 3.3] |
| fabricated_quotes | 2.4 | 2.1667 | -0.2333 | [-3.6667, 3.3] |
| copied_from_episodic | 0 | 0 | 0 | [0.0, 0.0] |
| adjusted_precision | 0.6907 | 0.681 | -0.0096 | [-0.1331, 0.1174] |

### C_vs_B

| Metric | Left | Right | Difference | 95% CI |
|---|---:|---:|---:|---|
| precision | 0.6986 | 0.7385 | 0.0399 | [-0.0588, 0.1511] |
| recall | 0.9333 | 0.9333 | 0.0 | [0.0, 0.0] |
| f1 | 0.7929 | 0.8237 | 0.0308 | [-0.037, 0.1061] |
| exact_quote_accuracy | 0.9183 | 0.9454 | 0.0271 | [-0.0818, 0.1361] |
| unsupported_requirements | 2.1667 | 1.2 | -0.9667 | [-3.9, 1.8] |
| fabricated_quotes | 2.1667 | 1.2 | -0.9667 | [-3.9, 1.8] |
| copied_from_episodic | 0 | 0.2 | 0.2 | [0.0, 0.6] |
| adjusted_precision | 0.681 | 0.6893 | 0.0082 | [-0.0817, 0.1058] |

## Quote-independent text diagnostic

| Condition | Text recall | Text precision |
|---|---:|---:|
| A | 0.6133 | 0.5525 |
| B | 0.6 | 0.5598 |
| C | 0.6444 | 0.575 |

## Duplicate-adjusted precision (diagnostic)

The official precision counts a duplicate extraction of the same expected item as another correct item. Adjusted precision counts each expected/extra item at most once.

| Condition | Official precision | Adjusted precision | Delta | Runs with duplicates |
|---|---:|---:|---:|---:|
| A | 0.6907 | 0.6907 | 0.0 | 0/5 |
| B | 0.7385 | 0.6893 | 0.0492 | 5/5 |
| C | 0.6986 | 0.681 | 0.0176 | 2/6 |

## Failure modes

- **A**: forbidden union = []; copied-from-episodic total = 0; failed runs = 3
- **B**: forbidden union = ['F01']; copied-from-episodic total = 1; failed runs = 3
- **C**: forbidden union = []; copied-from-episodic total = 0; failed runs = 2

## Per-run detail

### A

| run | n | precision | adj. precision | dups | recall | f1 | unsupported | elided | prefixed | paraphrase | fabricated |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| batch1:A_rep1 | 18 | 0.7778 | 0.7778 | 0 | 0.9333 | 0.8485 | 0 | 0 | 0 | 0 | 0 |
| batch1:A_rep2 | 25 | 0.56 | 0.56 | 0 | 0.9333 | 0.7 | 6 | 3 | 6 | 0 | 0 |
| batch2:A_rep1 | 18 | 0.7778 | 0.7778 | 0 | 0.9333 | 0.8485 | 0 | 0 | 0 | 0 | 0 |
| batch2:A_rep2 | 18 | 0.7778 | 0.7778 | 0 | 0.9333 | 0.8485 | 0 | 0 | 0 | 0 | 0 |
| batch2:A_rep3 | 25 | 0.56 | 0.56 | 0 | 0.9333 | 0.7 | 6 | 3 | 6 | 0 | 0 |

### B

| run | n | precision | adj. precision | dups | recall | f1 | unsupported | elided | prefixed | paraphrase | fabricated |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| batch1:B_rep1 | 19 | 0.7895 | 0.7368 | 1 | 0.9333 | 0.8554 | 0 | 0 | 0 | 0 | 0 |
| batch1:B_rep2 | 22 | 0.6818 | 0.6364 | 1 | 0.9333 | 0.788 | 3 | 3 | 3 | 0 | 0 |
| batch2:B_rep1 | 19 | 0.7895 | 0.7368 | 1 | 0.9333 | 0.8554 | 0 | 0 | 0 | 0 | 0 |
| batch2:B_rep2 | 22 | 0.6818 | 0.6364 | 1 | 0.9333 | 0.788 | 3 | 3 | 3 | 0 | 0 |
| batch2:B_rep3 | 20 | 0.75 | 0.7 | 1 | 0.9333 | 0.8317 | 0 | 0 | 0 | 0 | 0 |

### C

| run | n | precision | adj. precision | dups | recall | f1 | unsupported | elided | prefixed | paraphrase | fabricated |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| batch1:C_rep1 | 19 | 0.7895 | 0.7368 | 1 | 0.9333 | 0.8554 | 0 | 0 | 0 | 0 | 0 |
| batch1:C_rep2 | 27 | 0.5185 | 0.5185 | 0 | 0.9333 | 0.6666 | 7 | 7 | 7 | 0 | 0 |
| batch2:C_rep1 | 26 | 0.5385 | 0.5385 | 0 | 0.9333 | 0.6829 | 6 | 6 | 6 | 0 | 0 |
| batch2:C_rep2 | 19 | 0.7895 | 0.7368 | 1 | 0.9333 | 0.8554 | 0 | 0 | 0 | 0 | 0 |
| batch2:C_rep3 | 18 | 0.7778 | 0.7778 | 0 | 0.9333 | 0.8485 | 0 | 0 | 0 | 0 | 0 |
| batch2:C_rep4 | 18 | 0.7778 | 0.7778 | 0 | 0.9333 | 0.8485 | 0 | 0 | 0 | 0 | 0 |

