# Text-to-SQL Evaluation Results

Results of the text-to-SQL accuracy benchmark (see
[text2sql_evaluation.md](text2sql_evaluation.md)) on the **northwind** dataset
(90 cases: 30 easy / 30 medium / 30 hard). Every model is run on the same
dataset, so the numbers are directly comparable. To add a model, run the
benchmark against its connection, then add a row to the comparison table and a
detail section below.

Metric definitions are in
[text2sql_evaluation.md → Metrics](text2sql_evaluation.md#metrics). Latency is
end-to-end per case; "Valid" = validation rate, "Repair" = repair rate, "Mem" =
memory-match rate, "Tokens" = average tokens per case (0/n.a. if the provider
does not report usage).

## Model comparison

| Model | Provider | Reps | Overall | Easy | Medium | Hard | p50 | p95 | Valid | Repair | Mem | Tokens |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Deepseek-V4 (`deepseek-v4-pro`) | openai_compatible | 1 | **99%** | 100% | 100% | 97% | 6.8s | 19.6s | 100% | 0% | 97% | 127 |

> Add more models here as they are tested (same dataset, `--repeats` noted).

---

## Deepseek-V4 — `deepseek-v4-pro`

- **Provider:** openai_compatible · **Dataset:** northwind (90) · **Dialect:** sqlite · **Repeats:** 1 · **Run:** 2026-06-14
- **Overall execution accuracy: 99% (89/90)**, mean pass-rate 99%
- **Latency:** p50 6.8s · p95 19.6s · **Tokens:** ~127/case · **Outcomes:** 89 pass, 1 wrong_result

### By difficulty

| Tier | Accuracy | Cases | p50 latency |
|---|---:|---:|---:|
| Easy | 100% | 30 | 4.1s |
| Medium | 100% | 30 | 8.8s |
| Hard | 97% | 30 | 11.5s |

### By tag (weakest first; unlisted tags are 100%)

| Tag | Accuracy | Cases |
|---|---:|---:|
| conditional | 67% | 3 |
| group_by | 97% | 35 |
| aggregation | 98% | 51 |

### Failures

| Case | Difficulty | Outcome | Note |
|---|---|---|---|
| `hard_product_price_bands` | hard | wrong_result | The model bucketed prices into different bands than the canonical query — the band labels/thresholds ("low/mid/high") are subjective, so this case is inherently ambiguous. |
