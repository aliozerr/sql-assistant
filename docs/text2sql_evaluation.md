# Text-to-SQL Evaluation

This guide explains how the SQL Assistant text-to-SQL benchmark works: what it
measures, how it grades answers, which metrics it reports, how to run it, and how
to read and extend it.

## What it measures

The benchmark measures **execution accuracy**: for a natural-language question,
does the assistant produce SQL whose **result** matches the expected result?

It deliberately does **not** compare SQL strings. Two very different queries can
be equally correct, and a model should not be penalised for valid stylistic
choices (different joins, aliases, column order, helper columns). What matters is
whether the rows it returns are right.

Because the answer depends on the connected model's quality, the dataset is
organised into **easy / medium / hard** tiers so you can see where a given model
starts to struggle.

## How a case is graded

For every case the runner ([text2sql_runner.py](../src/sql_assistant/evaluation/text2sql_runner.py)):

1. Runs the **real pipeline** (`run_sql_pipeline_skeleton`) for the question, so
   the measured latency, tokens, memory match and repair reflect the actual
   product — not a stripped-down path.
2. Takes the model's generated SQL from the pipeline metadata.
3. Re-executes **both** the model's SQL and the case's `canonical_sql` against the
   **connected database**, read-only, with a high and equal row limit (so neither
   side is truncated by the chat display cap).
4. Compares the two result sets
   ([result_comparison.py](../src/sql_assistant/evaluation/result_comparison.py)).

The `canonical_sql` is the **ground truth**: its result, computed live against
your database, is what the model is graded against. There are no hand-written
expected rows to keep in sync.

Each case is run **k times** (default 3) to surface model non-determinism. A
single run is graded `pass` only if the result matches; the case as a whole
"passes" when it succeeds on a **majority** of its runs (`pass_rate >= 0.5`).

> The runner records LLM usage events while it runs, but the benchmark **rolls
> the session back**, so an evaluation does not pollute the workspace's real
> usage metrics. The report is then stored in a separate, committed transaction.

## Result comparison semantics

Comparison is **column-name and column-order agnostic** — only values matter.
Per-row matching has two strictness modes and an order flag:

| Knob | Values | Meaning |
| --- | --- | --- |
| `comparison_mode` | `subset` (default) | Every ground-truth value must appear in the model's row. Extra helper columns are tolerated. |
| `comparison_mode` | `exact` | The row's values must match exactly — no extra columns. |
| `ordered` | `false` (default) | Rows are matched as an unordered bag (one-to-one, via bipartite matching). |
| `ordered` | `true` | Rows are compared position-by-position — for ranking questions ("top 5", "highest first"). |

Additional rules:

- **Row count must match.** A model cannot pass by returning extra or missing
  rows, even in `subset` mode.
- **Numeric tolerance.** Numbers are rounded to 4 decimal places before
  comparison, and integers/floats/decimals of equal value compare equal
  (`120 == 120.0 == 120.00004`).
- **Strings** are trimmed but case-sensitive.
- **Types are tagged**, so the string `"1"` never equals the number `1`.

## Metrics

### Per attempt (one run of one case)

- **outcome** — one of:
  `pass`, `wrong_result`, `no_sql` (model produced none), `invalid_sql` (failed
  read-only validation), `exec_error` (generated SQL failed to run),
  `ground_truth_error` (the canonical SQL failed — usually a schema/dialect
  mismatch, see caveats), `pipeline_error`.
- **latency_ms** — end-to-end pipeline wall time.
- **execution_ms** — time to execute the model's SQL.
- **total_tokens** — LLM tokens consumed by the attempt.
- **memory_matched / memory_top_score** — whether approved query-memory examples
  were retrieved for the prompt, and the best similarity.
- **repaired** — whether the pipeline had to repair the SQL after an execution
  error.
- **validation_passed** — whether the generated SQL passed read-only validation.
- **proof data** — the model's generated SQL, the gold `canonical_sql`, both
  result-row previews and row counts, so the report can show the model's answer
  next to the ground truth.
- **efficiency profile (model vs. gold)** — on **PostgreSQL**, an
  `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` of both the model's SQL and the
  canonical SQL: estimated plan cost, actual execution time, buffer (I/O)
  traffic, and peak sort/hash `work_mem` — the defensible "how heavy is this
  query" proxy. Dialects without that accounting (e.g. SQLite) report execution
  time only.

### Aggregate (in the report)

Reported overall, **per difficulty**, and **per tag** (join, cte, window, …):

- **execution_accuracy** — fraction of cases that passed (majority over k runs).
- **mean_pass_rate** — average per-case pass rate (a finer-grained view that
  rewards partial consistency).
- **median_latency_ms / p95_latency_ms** — latency distribution across attempts.
- **avg_total_tokens** — average tokens per case.
- **memory_match_rate**, **repair_rate**, **validation_rate**.
- **outcome_counts** — histogram of attempt outcomes (where failures concentrate).

The run also records the **provider and model**, so running the same dataset
across different connected models gives a direct comparison.

## Running it

The benchmark runs against a workspace's existing **LLM** and **database**
connections (it uses the real, decrypted connections through the normal
read-only path).

### Prerequisites

- Run it from the project root with the same environment as the server (the
  venv active and `.env` configured) — it reads `.env` to reach the platform
  database and decrypt your connections. The API **server does not need to be
  running**; the CLI talks to the database and the model directly.
- The target workspace must already have an **LLM provider connection** and a
  **database connection** (create them in the app's Connections tab).

### What one run does

Each case makes a **real model call** (the API generates the SQL) and runs
**two read-only queries** on your database — the model's SQL and the case's
`canonical_sql` — then compares the two result sets (see *How a case is
graded*). So a run costs real tokens and takes real time:

> Each dataset has **150 cases** (50 easy / 50 medium / 50 hard), so `--repeats 3`
> is **450 model calls**. Start with `--repeats 1` to confirm everything works
> before a full run.

### Command

```bash
python -m sql_assistant.evaluation.text2sql_benchmark \
  --workspace-id <WORKSPACE_UUID> \
  --llm-connection-id <LLM_CONNECTION_UUID> \
  --database-connection-id <DATABASE_CONNECTION_UUID> \
  --repeats 1
```

- **`--dataset NAME`** selects which bundled dataset to run — `northwind`
  (default, SQLite) or `pagila` (PostgreSQL). You can also pass a `*.json`
  filename that lives in the datasets folder. **Match the dataset's dialect to
  the connected database** (Pagila canonical SQL is PostgreSQL); a mismatch
  surfaces as `ground_truth_error`.
- **`--limit N`** runs only the first N cases — use it for a quick check (e.g.
  `--limit 3`) before committing to the full run.
- Progress is printed to **stderr** as each case finishes (e.g.
  `[12/150] medium_revenue_per_category: pass (pass 100%, 4200ms)`), so a long run
  isn't silent — and it stays out of the JSON report on stdout.
- To compare models, run it once per LLM connection with a descriptive `--name`.

### Finding the connection IDs

The three IDs live in the platform database. The easiest way to read them is
from the app's API responses — open the app, then in the browser dev tools
(F12) **Network** tab look at:

- `GET /workspaces` → the workspace `id`
- `GET /workspaces/{id}/llm-providers` → the LLM connection `id`
- `GET /workspaces/{id}/database-connections` → the database connection `id`

(Or query the platform database directly, e.g. `SELECT id, name FROM workspaces;`.)

### Where the output goes

- **Standard output** — the full report is always printed as JSON. Redirect it
  to keep a copy:

  ```bash
  python -m sql_assistant.evaluation.text2sql_benchmark ... > report.json
  ```

- **The database** — only with `--store`. The report is committed as an
  **`EvaluationRun`** row (plus a maintenance run, which appears under *Recent
  maintenance jobs* in the app); the printed JSON then also includes the
  `evaluation_run_id`.

The runner's LLM usage events are **rolled back**, so an evaluation does not
pollute the workspace's real usage metrics — the only persisted records are the
evaluation/maintenance run when you pass `--store`.

## Proof & efficiency reports (multi-model)

`sql-assistant-benchmark-report` runs the dataset for **one or more** models and
writes human- and machine-readable report files instead of a JSON blob:

```bash
sql-assistant-benchmark-report \
  --workspace-id <WORKSPACE_UUID> \
  --database-connection-id <DATABASE_CONNECTION_UUID> \
  --llm-connection-id <MODEL_A_UUID> \
  --llm-connection-id <MODEL_B_UUID> \
  --dataset pagila \
  --repeats 3 \
  --report-dir benchmark_reports
```

For each model it writes, into `--report-dir`:

- **`<model>_<dataset>.md`** — a **proof report**: per case, the question, the
  gold `canonical_sql` and its result next to the model's SQL and its result, the
  pass/fail reason, and the model-vs-gold efficiency line (time / cost / buffers /
  peak memory). **Failures are listed first**, then a sample of passes, so "where
  it did badly" is as visible as "where it did well".
- **`<model>_<dataset>.csv`** — one row per case with the accuracy + efficiency
  columns, for spreadsheets/plots.

With **two or more** `--llm-connection-id`s it also writes
**`comparison_<dataset>.md`** — a table ranking the models by accuracy (overall
and per tier), median latency, and median model/gold execution-time ratio. Run it
once with several `--llm-connection-id` flags to compare, e.g., DeepSeek vs. a
local model on the same dataset and database.

## Interpreting results

- **execution_accuracy** is the headline number; read it together with the
  **by_difficulty** breakdown — a model can be near-perfect on easy aggregates
  and weak on hard CTE/window questions.
- **by_tag** tells you *what kind* of SQL trips the model up (joins, window
  functions, date logic, …).
- A high **repair_rate** or **wrong_result** count with low **invalid_sql**
  means the model writes runnable-but-wrong SQL — a different problem than
  syntactically broken output.
- **mean_pass_rate** below **execution_accuracy** signals flakiness: the model
  is right sometimes and wrong other times for the same question.

## The datasets

Two datasets ship with the harness; pick one with `--dataset` (default
`northwind`):

| Dataset | Dialect | Cases | Notes |
| --- | --- | --- | --- |
| [northwind_text2sql.json](../src/sql_assistant/evaluation/datasets/northwind_text2sql.json) | SQLite | 150 (50 / 50 / 50) | Classic Northwind; PascalCase identifiers, `` `Order Details` `` with a space. |
| [pagila_text2sql.json](../src/sql_assistant/evaluation/datasets/pagila_text2sql.json) | PostgreSQL | 150 (50 / 50 / 50) | Pagila / DVD-rental; lower-case snake_case, harder and more compositional. Date-bounded cases are **year-relative** so they hold regardless of how a copy is dated. |

Each case:

```json
{
  "id": "medium_revenue_per_category",
  "difficulty": "medium",
  "question": "What is the total revenue per product category? ...",
  "canonical_sql": "SELECT cat.CategoryName, SUM(...) AS revenue FROM ...",
  "comparison_mode": "subset",
  "ordered": false,
  "tags": ["join", "aggregation", "group_by"],
  "notes": null
}
```

Difficulty tiers:

- **easy** — single table; simple filter / aggregate / distinct / count.
- **medium** — 2–3 table joins, `GROUP BY` / `HAVING`, top-N ordering, date
  ranges.
- **hard** — CTEs, window functions, subqueries (scalar/correlated),
  multi-join, conditional/percentage logic, anti-joins.

### Adding cases or a new dataset

1. Add an object to the `cases` array with a unique `id`.
2. Write a **correct** `canonical_sql` for the **target schema/dialect** — this
   is the ground truth, so its correctness is what makes the case meaningful.
3. Set `ordered: true` only for ranking questions; use `exact` mode only when
   extra columns should be rejected.
4. To add a **new** dataset, drop a `<name>_text2sql.json` file in the datasets
   folder and run it with `--dataset <name>`; no code change is needed.
5. The loader ([dataset.py](../src/sql_assistant/evaluation/dataset.py)) validates
   structure and rejects duplicate ids; `tests/test_eval_dataset.py` confirms the
   bundled datasets stay well-formed (and that every Pagila `canonical_sql`
   parses as read-only PostgreSQL).

## Caveats and limitations

- **Schema/dialect must match.** Each dataset's `canonical_sql` targets a
  specific database: **Northwind on SQLite** (PascalCase identifiers,
  `` `Order Details` `` with a space, SQLite functions like
  `strftime`/`julianday`) and **Pagila on PostgreSQL** (snake_case identifiers,
  `EXTRACT`/`DATE_TRUNC`, window functions). Run each `--dataset` against a
  database of the matching engine; a mismatch surfaces as the
  `ground_truth_error` outcome, which flags a dataset/DB mismatch rather than a
  model mistake.
- **Ground truth is only as good as the canonical SQL.** A wrong canonical query
  poisons that case; spot-check new cases against the real database.
- **Window-function ties.** A few "top per group" cases assume no exact ties at
  the maximum; genuine ties can make the comparison ambiguous.
- **Non-determinism.** Cloud models vary run-to-run even at temperature 0; that
  is exactly why cases are repeated and `pass_rate` is reported.
- **Cost is not yet reported.** Token counts are captured; a monetary estimate
  (tokens × model price) is a natural future addition.

## Files

| File | Purpose |
| --- | --- |
| [result_comparison.py](../src/sql_assistant/evaluation/result_comparison.py) | Result-set equivalence (the grading core). |
| [dataset.py](../src/sql_assistant/evaluation/dataset.py) | Dataset loading and validation. |
| [datasets/northwind_text2sql.json](../src/sql_assistant/evaluation/datasets/northwind_text2sql.json) | The 150-case Northwind (SQLite) dataset (50/50/50). |
| [datasets/pagila_text2sql.json](../src/sql_assistant/evaluation/datasets/pagila_text2sql.json) | The 150-case Pagila (PostgreSQL) dataset (50/50/50). |
| [text2sql_runner.py](../src/sql_assistant/evaluation/text2sql_runner.py) | Runs the pipeline per case and grades it. |
| [text2sql_benchmark.py](../src/sql_assistant/evaluation/text2sql_benchmark.py) | Aggregation, report, storage and CLI (`--dataset` selector). |
