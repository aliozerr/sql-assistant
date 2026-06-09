# Cross-Database Quality And Benchmark Plan

This document captures the next quality track for SQL Assistant after the
Vanna-style platform foundation. MCP remains intentionally out of scope until
the product needs agent-facing tools. The focus here is measuring whether the
web product answers questions correctly across different databases, schemas,
LLM providers, models, memory states, and visualization requests.

## Product Decisions

- Query memory remains manually reviewed for now.
- Approved memory may guide, adapt, or shape SQL generation, but automatic
  approval is deferred until real behavior is observed across several
  databases.
- Exact SQL text is not the primary correctness target. Equivalent SQL is
  acceptable when the executed result matches the expected answer.
- Visualization should stay model-guided with backend validation. Better
  models should improve chart selection and JSON contract adherence, but the
  backend must continue to reject invalid or unsafe specs.
- Metrics should evolve from operational observability into quality
  observability: memory benefit, judge warnings, feedback split, visualization
  success, and per-database/per-model accuracy.

## Goals

Answer these questions with evidence instead of intuition:

- Which models work best for each connected database and dialect?
- Does approved memory improve SQL correctness or only add prompt noise?
- At which similarity score should the assistant adapt existing SQL versus use
  examples versus generate from schema context?
- Which question types fail most often: lookup, joins, aggregations, date
  logic, ratios, distributions, or ambiguous business terms?
- Which visualization types are reliable, and when should the system fall back
  to tables?
- How often do safety, validation, quality, LLM judge, and result coverage
  checks catch real problems?

## Database Coverage

Start with three open-source/sample databases:

1. **Northwind**
   - Current familiar baseline.
   - Good for orders, customers, products, categories, suppliers, shipping, and
     basic revenue questions.

2. **Pagila or Sakila**
   - PostgreSQL/MySQL-style film rental schema.
   - Good for many joins, payments, inventory, rentals, customers, staff, date
     grouping, and stored routines.

3. **Chinook**
   - Music store schema.
   - Good for customers, invoices, tracks, albums, artists, genres, playlists,
     and revenue breakdowns.

Optional later databases:

- AdventureWorks for richer sales/manufacturing scenarios.
- TPC-H or DuckDB sample datasets for analytical joins and larger row counts.
- A small intentionally messy schema with unclear names to test ambiguity
  handling.

## Question Dataset Shape

Each database should have 15-25 benchmark questions split by difficulty:

- **Easy**
  - Simple lookup.
  - Count rows.
  - List top-N by one metric.
  - Filter by exact value.

- **Medium**
  - One or two joins.
  - Group by category/date.
  - Sort by aggregate.
  - Date bucket or time window.
  - Share/percentage calculations.

- **Hard**
  - Multiple joins with potential alternate paths.
  - Ratio or contribution-to-total queries.
  - Latest/earliest per group.
  - Distribution/histogram questions.
  - Ambiguous business phrasing where the expected assumption must be written.

Each case should include:

- `database_id`
- `question`
- `difficulty`
- `tags`
- `expected_result_query` or stored expected result fixture
- result comparison mode:
  - ordered rows,
  - unordered rows,
  - scalar metric,
  - grouped aggregate,
  - approximate numeric tolerance,
  - date/time normalization
- optional expected visualization type
- optional memory setup:
  - no memory,
  - medium similarity example,
  - strong similarity approved SQL,
  - stale schema memory that must be ignored

## Correctness Criteria

The evaluator should execute the model-generated SQL and compare results to a
trusted expected result. It should not require identical SQL text.

A case passes when:

- SQL validation passes.
- Execution succeeds within timeout and row limits.
- Returned columns can be mapped to expected result fields.
- Row counts and grouped keys match, or match the case's declared comparison
  mode.
- Numeric values match within configured tolerance.
- Dates/timestamps normalize to the expected granularity.
- The final answer is faithful to the result sample.
- Visualization, when expected, produces a valid backend-approved chart spec.

A case fails or warns when:

- The model uses unknown tables/columns/routines.
- The query executes but returns the wrong rows or aggregates.
- The query only returns a capped subset when the user asked for all results.
- The model invents business definitions not present in metadata or memory.
- The answer contradicts the SQL result.
- Visualization falls back to table for an obvious chart request, or picks an
  invalid/inappropriate chart.

## Memory Policy Under Test

Keep manual review as the source of truth for approved memory. The benchmark
should test runtime usage without changing review policy.

Memory scenarios:

1. **Cold start**
   - No approved memories.
   - SQL must be generated from schema/routine context and conversation context.

2. **Example-guided generation**
   - Similarity is above `QUERY_MEMORY_MIN_SIMILARITY` but below
     `QUERY_MEMORY_STRONG_SIMILARITY`.
   - Model should use examples as patterns, not copy them blindly.

3. **Strong-match adaptation**
   - Similarity is above `QUERY_MEMORY_STRONG_SIMILARITY` and schema hash is
     compatible.
   - Model should start from top approved SQL, verify compatibility, and adapt
     only what the current question requires.

4. **Schema mismatch**
   - Similarity is strong but schema hash is incompatible.
   - Memory SQL must stay out of the prompt and should not be reused.

5. **Negative feedback/stale quality**
   - Approved memory has warning signals.
   - The evaluator should confirm whether retrieval policy excludes or flags it
     according to the current product rule.

Useful memory metrics:

- memory retrieval status distribution
- top similarity score
- strong match rate
- memory-used pass rate
- no-memory pass rate
- memory uplift by database, model, difficulty, and tag
- wrong-reuse rate
- schema-mismatch exclusion count

## Metadata And Routine Context Checks

The benchmark should verify that the model receives enough context without
overloading the prompt.

Schema selection, routine handling, workspace maintenance status, and latency
metric decisions are tracked in
`docs/schema_context_and_metrics_decisions.md`.

Schema context expectations:

- Include selected tables, columns, data types, nullability, primary keys, and
  foreign keys.
- Include FK-neighbor tables when a question matches one side of a relationship.
- Bound selected tables and string values.
- Fall back to full small schemas when no metadata term matches.

Routine context expectations:

- Include selected stored routine names, routine type, return type, schema, and
  parameters.
- Keep routine context bounded.
- Do not encourage unsafe stored procedure execution.
- Only allow routine/function usage later if a separate read-only allowlist and
  validator policy exists.

The benchmark should record prompt context metadata such as selected table
count, selected routine count, memory strategy, conversation message count, and
prompt fallback reasons.

## Visualization Evaluation

Visualization should be evaluated separately from SQL correctness because a
correct query can still produce a poor chart.

Initial chart checks:

- `table`: default for wide/detail results.
- `metric`: one row with one to three numeric measures.
- `bar`: ranked or grouped categorical comparisons.
- `line`: time or ordered period trend.
- `pie`/`donut`: small meaningful part-of-whole category shares.
- `histogram`: numeric distribution or bucket/frequency requests.

Metrics:

- planner success rate
- backend validation failure rate
- table fallback rate
- expected chart match rate
- invalid JSON rate
- unsupported chart type rate
- chart render smoke pass rate

## Provider And Model Matrix

Run every dataset against at least:

- one primary high-quality model,
- one cheaper/faster model,
- one Groq/OpenAI-compatible model when rate limits allow,
- any local/open-source model being considered for offline use.

Store these dimensions:

- provider type
- model name
- database provider
- database fixture version/hash
- embedding provider/model
- memory enabled/disabled
- visualization enabled/disabled
- prompt version/hash
- SQL validator version or app commit SHA

## Metrics To Add

Move beyond operational counters toward quality counters:

- total questions
- SQL generation success rate
- validation failure rate
- execution failure rate
- result correctness rate
- answer faithfulness pass/warning/fail rate
- memory hit rate
- memory strong-match rate
- memory uplift
- wrong memory reuse rate
- judge warning rate
- feedback split
- visualization success/fallback rate
- per-database/per-model accuracy
- token and latency by operation, model, database, and difficulty

## Suggested Implementation Slices

1. Add this plan and roadmap references.
2. Define the benchmark case schema and result comparison modes.
3. Add Northwind golden cases for easy/medium/hard questions.
4. Add Pagila/Sakila fixture documentation and golden cases.
5. Add Chinook fixture documentation and golden cases.
6. Extend the benchmark runner to execute generated SQL and compare results.
7. Add memory scenario fixtures: cold, medium match, strong match, mismatch.
8. Add visualization expected-type checks.
9. Store benchmark result summaries in evaluation runs.
10. Add Metrics dashboard fields for quality observability.

## Acceptance Criteria

- At least three databases have benchmark fixtures and golden expected results.
- Each database has easy, medium, and hard cases.
- The evaluator compares execution results, not exact SQL strings.
- Provider/model runs can be compared on the same dataset.
- Memory-enabled and memory-disabled runs can be compared.
- Strong-match memory adaptation is measurable.
- Visualization success/fallback is measured separately.
- Metrics can answer whether memory, judge, and visualization improve or harm
  the user-visible answer.
