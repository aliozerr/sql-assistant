# Text-to-SQL Evaluation Results — Pagila

Results of the text-to-SQL accuracy benchmark (see
[text2sql_evaluation.md](text2sql_evaluation.md)) on the **pagila** dataset
(120 cases: 40 easy / 40 medium / 40 hard, PostgreSQL). Every model is run on the
same dataset, so the numbers are directly comparable. To add a model, run the
benchmark against its connection (`--dataset pagila`), then add a row to the
comparison table and a detail section below.

Pagila is deliberately **harder and more compositional than Northwind** (more
multi-join aggregation, window functions, correlated/anti-join subqueries,
self-joins, revenue-share percentages and per-group ranking), so every model
scores lower here than on Northwind — the drop concentrates in the **medium and
hard** tiers. The Northwind numbers are in [eval_results.md](eval_results.md).

Metric definitions are in
[text2sql_evaluation.md → Metrics](text2sql_evaluation.md#metrics). Latency is
end-to-end per case; "Valid" = validation rate, "Repair" = repair rate, "Mem" =
memory-match rate. Token counts are omitted because none of these providers
reported generation usage on this run.

All runs: dataset pagila (120), dialect postgres, `--repeats 1`, run 2026-06-14.
Every one of the 120 `canonical_sql` queries was independently executed against
the live Pagila database first and returned without error, so a failure below is
the **model's** SQL diverging from the ground-truth result, not a broken case.

## Model comparison

| Model | Overall | Easy | Medium | Hard | p50 | p95 | Valid | Repair | Mem |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Deepseek-V4** (`deepseek-v4-pro`) | **82%** (98/120) | 100% | 70% | 75% | 7.6s | 19.2s | 98% | 0% | 80% |
| **mimo-v2.5** (`mimo-v2.5`) | **82%** (98/120) | 92% | 82% | 70% | 4.3s | 8.3s | 100% | 0% | 80% |
| **mimo-v2.5-pro** (`mimo-v2.5-pro`) | **81%** (97/120) | 95% | 80% | 68% | 4.3s | 7.1s | 100% | 0% | 80% |
| **DeepSeek-V4-Flash** (`deepseek-v4-flash`) | **74%** (89/120) | 95% | 70% | 57% | 4.8s | 15.5s | 99% | 0% | 80% |
| **MiniMax-M3** (`minimax-m3:cloud`) | **n/a** (endpoint) | — | — | — | 0.5s | 0.9s | 0% | 0% | 80% |
| **nex-n2-pro** (`nex-agi/nex-n2-pro:free`) | **0%** (0/120) | 0% | 0% | 0% | 0.6s | 1.7s | 0% | 0% | 80% |

All providers are `openai_compatible`. Sorted by overall accuracy.

### Takeaways

- **Deepseek-V4 and mimo-v2.5 tie for the lead at 82% (98/120)** but with
  opposite shapes: Deepseek-V4 is perfect on easy (100%) and strongest on hard
  (75%), while mimo-v2.5 gives up a few easy cases (92%) but leads on medium
  (82%). Either is a reasonable default.
- **mimo-v2.5 (82%) again edged out mimo-v2.5-pro (81%)** — same as Northwind,
  the "pro" variant is not an upgrade for this task (weaker on hard, 68% vs 70%).
- **DeepSeek-V4-Flash trades accuracy for speed**: 74% overall, with the loss
  concentrated in **hard** (57%). It is fast (p50 4.8s) but its hard-tier SQL is
  noticeably less reliable than the full Deepseek-V4.
- **The hard tier is where Pagila bites**: every working model lands between 57%
  and 75% on hard, driven by window-function percentages, per-group top-1, and
  multi-join revenue aggregation (see *Dataset observations*).
- **MiniMax-M3 could not be measured**: it returned **no SQL on all 120 cases**
  in ~0.5s each (validation rate 0%). It scored 96% on Northwind, so this is an
  **endpoint problem, not the dataset** — the `:cloud` endpoint appears to be
  gated (subscription/rate limit) and returned empty responses. Re-run it once
  the endpoint is available.
- **nex-n2-pro (free) collapsed again** (0/120, all `no_sql`) exactly as on
  Northwind — the free endpoint returns empty responses for these prompts and is
  not usable for this task as configured.

---

## Deepseek-V4 — `deepseek-v4-pro`

- Provider: openai_compatible · Overall **82% (98/120)** · p50 7.6s · p95 19.2s
- By difficulty: Easy 100% · Medium 70% · Hard 75%

**Failures (22):** 18 `wrong_result`, 2 `invalid_sql`, 2 `no_sql`. Concentrated in
the **per-store / per-staff aggregation** cluster (`medium_rentals_per_store`,
`medium_customers_per_store`, `medium_inventory_per_store`, `medium_revenue_per_store`,
`medium_rentals_per_staff`, `medium_revenue_per_staff`, `hard_most_popular_category_per_store`)
where the model returned per-row results instead of the 2-row store/staff grain;
plus tie-sensitive ranking (`medium_top10_films_by_rentals`, `hard_top5_films_by_actor_count`,
`hard_top5_customers_by_rentals`), per-group top-1 (`hard_top_actor_per_category`,
`hard_longest_film_per_category`), window-share (`hard_revenue_share_per_category`),
and two `invalid_sql` (`hard_revenue_rank_per_store`, `hard_films_in_both_stores`).

## mimo-v2.5 — `mimo-v2.5`

- Provider: openai_compatible (api.xiaomimimo.com) · Overall **82% (98/120)** · p50 4.3s · p95 8.3s
- By difficulty: Easy 92% · Medium 82% · Hard 70%

**Failures (22):** 21 `wrong_result`, 1 `no_sql`. Easy misses are the ambiguous
`easy_active_customers` (584 vs 599, see observations) and `easy_count_payments`.
Hard misses cluster on window/percentage and per-group cases
(`hard_revenue_share_per_category`, `hard_revenue_per_rating_share`,
`hard_top_actor_per_category`, `hard_longest_film_per_category`,
`hard_top5_films_by_actor_count`) plus ranking order
(`medium_top5_categories_by_revenue`, `hard_top3_countries_by_revenue`).

## mimo-v2.5-pro — `mimo-v2.5-pro`

- Provider: openai_compatible (api.xiaomimimo.com) · Overall **81% (97/120)** · p50 4.3s · p95 7.1s
- By difficulty: Easy 95% · Medium 80% · Hard 68%

**Failures (23):** 22 `wrong_result`, 1 `exec_error` (`medium_rentals_per_store`,
ProgrammingError). Same ambiguous easy cases as mimo-v2.5 (`easy_active_customers`,
`easy_count_payments`) and a similar hard-tier profile (percentage/window,
per-group top-1, revenue-per-store), plus off-by-one results
(`hard_films_never_rented` 42 vs 43, `hard_avg_payment_per_customer_country` 108 vs 109).

## DeepSeek-V4-Flash — `deepseek-v4-flash`

- Provider: openai_compatible · Overall **74% (89/120)** · p50 4.8s · p95 15.5s
- By difficulty: Easy 95% · Medium 70% · Hard 57%

**Failures (31):** 30 `wrong_result`, 1 `invalid_sql`. The widest medium/hard
spread of the working models — revenue aggregation per category/store/staff,
window-share, per-group top-1, ranking order, the ambiguous `easy_active_customers`,
and `hard_films_in_both_stores` (returned 0 vs 563). Fast but the least reliable
on compositional SQL.

## MiniMax-M3 — `minimax-m3:cloud`

- Provider: openai_compatible (Ollama cloud) · Overall **not measurable** · p50 0.5s
- By difficulty: Easy — · Medium — · Hard —

**All 120 cases `no_sql`** (validation rate 0%, ~0.5s each). The endpoint
returned empty responses for every prompt — a subscription/rate gate, not a
modeling result (MiniMax-M3 scored 96% on Northwind). Re-run when the `:cloud`
endpoint is available to get a real number.

## nex-n2-pro — `nex-agi/nex-n2-pro:free`

- Provider: openai_compatible (OpenRouter free tier) · Overall **0% (0/120)** · p50 0.6s
- By difficulty: Easy 0% · Medium 0% · Hard 0%

**All 120 cases `no_sql`.** The free endpoint returns empty responses for these
prompts (it managed 41% on the simpler Northwind set but produced no SQL on every
Pagila case). Not usable for this task as configured.

## Dataset observations

Several cases failed across *most* working models in ways that point at the
**dataset**, not the models — candidates to reword, relax, or replace (mirrors
the Northwind self-review). Tracked as a follow-up:

- **Ambiguous "active customers"** (`easy_active_customers`): Pagila has both an
  integer `active` column (584 ones) and a boolean `activebool` (599 true). The
  canonical uses `active = 1`; models that used `activebool` got 599. Either
  reword to name the column or accept both answers.
- **Ambiguous "per store" grain** (`medium_revenue_per_store`,
  `hard_revenue_rank_per_store`): a payment links to a store only via its staff
  member, so "revenue per store" has several defensible joins
  (staff→store vs inventory→store vs customer→store) that yield different
  numbers. Pin the intended join in the question.
- **Tie-sensitive per-group top-1 / ranking**
  (`hard_longest_film_per_category`, `hard_top_actor_per_category`,
  `hard_top5_films_by_actor_count`, `medium_top10_films_by_rentals`,
  `medium_top10_cities_by_customers`): exact ties at the boundary make
  position-by-position comparison fragile. Already flagged inline in the dataset
  `notes`; they are weak discriminators.
- **Include-zero ambiguity** (`medium_count_rentals_per_film`: 958 vs 1000):
  whether films with zero rentals should appear. Specify "films that have been
  rented" vs "all films".
- **Window-share precision** (`hard_revenue_share_per_category`,
  `hard_revenue_per_rating_share`): models compute the percentage with different
  rounding/precision than the canonical.
- **Trivially-empty ground truth** (`hard_customers_no_rentals`,
  `hard_categories_no_nc17`): both return 0 rows on real Pagila (every customer
  has rentals; every category has an NC-17 film), so all four working models
  "passed" them by returning nothing — weak discriminators worth replacing with
  guaranteed-non-empty anti-join variants.
