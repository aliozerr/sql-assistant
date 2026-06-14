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
memory-match rate, "Tokens" = average tokens per case. Token counts depend on
the provider reporting usage, so treat cross-provider token comparisons
cautiously (providers that don't report generation usage show only the constant
retrieval-embedding component).

All runs: dataset northwind (90), dialect sqlite, `--repeats 1`, run 2026-06-14.

## Model comparison

| Model | Overall | Easy | Medium | Hard | p50 | p95 | Valid | Repair | Mem | Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Deepseek-V4** (`deepseek-v4-pro`) | **99%** (89/90) | 100% | 100% | 97% | 6.8s | 19.6s | 100% | 0% | 97% | 127 |
| **MiniMax-M3** (`minimax-m3:cloud`) | **96%** (86/90) | 93% | 100% | 93% | 6.8s | 15.2s | 100% | 0% | 97% | 73 |
| **DeepSeek-V4-Flash** (`deepseek-v4-flash`) | **94%** (85/90) | 100% | 97% | 87% | 3.6s | 9.5s | 100% | 0% | 97% | 73 |
| **nex-n2-pro** (`nex-agi/nex-n2-pro:free`) | **41%** (37/90) | 87% | 37% | 0% | 0.7s | 40.6s | 100% | 0% | 97% | 73 |

All providers are `openai_compatible`. Sorted by overall accuracy.

### Takeaways

- **Deepseek-V4** is the most accurate (99%) at moderate latency.
- **DeepSeek-V4-Flash** trades ~5 points of accuracy for ~2× speed (p50 3.6s);
  the drop is concentrated in **hard** cases (87%).
- **MiniMax-M3** is well balanced (96%); its only easy misses are off-by-one
  `DISTINCT` results where a NULL country/city is counted differently.
- **nex-n2-pro (free)** collapsed (41%): it returned **no SQL on 51 cases**
  (almost all medium/hard). The free endpoint appears to return empty responses
  under load — effectively unusable for this task.
- **`hard_product_price_bands` failed on all four models** — the band
  labels/thresholds are subjective, so it's a poor discriminator and a good
  candidate to reword or drop from the dataset.

---

## Deepseek-V4 — `deepseek-v4-pro`

- Provider: openai_compatible · Overall **99% (89/90)** · p50 6.8s · p95 19.6s · ~127 tokens/case
- By difficulty: Easy 100% · Medium 100% · Hard 97%

**Failures (1):**

| Case | Outcome | Note |
|---|---|---|
| `hard_product_price_bands` | wrong_result | Bucketed prices into different bands (subjective labels/thresholds). |

## MiniMax-M3 — `minimax-m3:cloud`

- Provider: openai_compatible · Overall **96% (86/90)** · p50 6.8s · p95 15.2s
- By difficulty: Easy 93% · Medium 100% · Hard 93%

**Failures (4):**

| Case | Difficulty | Outcome | Note |
|---|---|---|---|
| `easy_distinct_customer_countries` | easy | wrong_result | Off by one (22 vs 21) — NULL country in `DISTINCT`. |
| `easy_distinct_customer_cities` | easy | wrong_result | Off by one (70 vs 69) — NULL city in `DISTINCT`. |
| `hard_orders_above_average_freight` | hard | wrong_result | Result rows differ from the expected set. |
| `hard_product_price_bands` | hard | wrong_result | Subjective price banding. |

## DeepSeek-V4-Flash — `deepseek-v4-flash`

- Provider: openai_compatible · Overall **94% (85/90)** · p50 3.6s · p95 9.5s (fastest)
- By difficulty: Easy 100% · Medium 97% · Hard 87%

**Failures (5):**

| Case | Difficulty | Outcome | Note |
|---|---|---|---|
| `medium_top3_categories_by_products` | medium | wrong_result | Ranking order differs (row 1). |
| `hard_percentage_orders_to_germany` | hard | wrong_result | Percentage computed differently. |
| `hard_percentage_discontinued` | hard | wrong_result | Percentage computed differently. |
| `hard_avg_order_value_per_customer` | hard | wrong_result | Result rows differ from the expected set. |
| `hard_product_price_bands` | hard | wrong_result | Subjective price banding. |

## nex-n2-pro — `nex-agi/nex-n2-pro:free`

- Provider: openai_compatible (OpenRouter free tier) · Overall **41% (37/90)** · p50 0.7s · p95 40.6s
- By difficulty: Easy 87% · Medium 37% · Hard 0%

**Failures (53):** 51 × `no_sql` (the model returned no SQL — almost every medium
and **all** hard cases) plus 2 off-by-one `DISTINCT` `wrong_result`s. The free
endpoint returns empty responses for non-trivial prompts, so it is not usable
for this task as configured.
