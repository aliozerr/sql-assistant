# Phase 10 Plan: Metrics And Evaluation Observability

Phase 10 adds the first workspace-scoped metrics and evaluation observability
slice. It makes provider/model usage, operation status, token usage, latency,
and local benchmark runs visible without trying to finish every product KPI in
one PR.

## Goal

Create workspace-scoped observability that can answer the initial questions:

- Which providers and models are used most?
- How many queries succeed or fail?
- Where does latency come from?
- How many tokens are consumed per operation?

The broader product questions below are explicitly deferred to a follow-up
metrics slice:

- Does memory retrieval improve SQL generation quality?
- How often do safety, quality, judge, or visualization steps warn or fail?
- How does user feedback split by provider, model, and workflow?

Metrics must be useful for product decisions without exposing credentials,
provider keys, database secrets, or sensitive result row values.

## Scope

Phase 10 includes:

- Usage event storage for measured operations.
- Provider usage normalization when token metadata is available.
- Query pipeline instrumentation.
- Workspace-level metrics summary endpoints.
- Frontend Metrics navigation and dashboard.
- Initial charts for token usage over time, operation breakdown, status split,
  and provider/model comparison.
- Evaluation run foundations for provider/model benchmarking.

Phase 10 does not need to build a full analytics warehouse or production-grade
billing system. Cost estimation is intentionally deferred until provider/model
pricing can be configured explicitly. Unknown token values must remain `null`
rather than being guessed.

Memory hit-rate trends, judge warning-rate KPIs, feedback split charts, and
broader quality analytics are intentionally deferred so this phase stays a
reviewable observability foundation.

## Usage Event Contract

Each measured operation should create a secretless usage event with:

- `workspace_id`
- `user_id`
- `chat_session_id`
- `llm_provider_connection_id`
- `database_connection_id`
- `model`
- `operation_type`
- `input_tokens`
- `output_tokens`
- `total_tokens`
- `duration_ms`
- `status`
- `error_code`
- bounded metadata

Initial operation types:

- `sql_generation`
- `answer_synthesis`
- `llm_judge`
- `visualization_planner`
- `embedding`

Initial statuses:

- `succeeded`
- `failed`
- `skipped`

## Backend Work

1. Add usage event model, migration, and service helpers.
2. Normalize provider usage metadata from LLM responses when available.
3. Instrument SQL generation, answer synthesis, LLM judge, visualization
   planner, and embedding calls.
4. Add workspace-scoped summary query helpers.
5. Add Metrics API endpoints.
6. Add evaluation run storage for repeatable provider/model benchmarks.
7. Add CLI/report commands for local benchmark runs.

## Frontend Work

1. Add a Metrics nav item.
2. Add workspace-level summary cards:
   - success rate
   - total tokens
   - average latency
   - failed event count
3. Add initial charts:
   - token usage over time
   - operation type breakdown
   - status split
   - provider/model comparison
4. Keep raw operational details in audit logs or detailed traces, not in the
   Metrics overview.

Deferred frontend metrics:

1. Add workspace-level summary cards:
   - total questions
   - failure rate
   - token usage
   - memory hit rate
   - judge warning rate
   - feedback split
2. Add broader charts:
   - average latency over time
   - success versus failure over time
   - feedback split
   - memory hit rate trend

## Evaluation Strategy

Use several layers:

1. CI smoke eval
   - Small deterministic fixtures.
   - Fast enough to run frequently.

2. Local benchmark
   - Northwind and other sample databases.
   - Compares provider/model configurations.

3. Manual regression eval
   - Larger golden set.
   - Reports accuracy, safety, latency, token usage, memory usage, and warning rate.

4. Production replay eval
   - Uses anonymized and secretless metadata only.
   - Never stores credentials or raw sensitive result values.

## Acceptance Criteria

- Metrics are scoped by workspace.
- Usage events never store provider keys, database credentials, or raw sensitive
  row values.
- Token values are stored only when available; unknown values remain `null`.
- Different LLM providers and models can be compared on the same evaluation
  dataset.
- Query latency is visible by operation type.
- Frontend Metrics charts render from backend summaries rather than raw audit
  logs.
- Tests cover usage event storage, provider usage normalization, and workspace
  scoping.

Deferred acceptance criteria:

- The product can report whether memory retrieval correlates with better SQL
  quality and fewer warnings.
- Judge warning rate, memory hit rate, and feedback split are available as
  first-class metrics.

## Suggested Slices

1. Add this plan.
2. Add usage event model, migration, service, and tests.
3. Add provider usage normalization helpers.
4. Instrument SQL generation and answer synthesis.
5. Instrument LLM judge, visualization planner, and embedding.
6. Add workspace metrics summary service and API endpoint.
7. Add Metrics frontend view with summary cards and charts.
8. Add evaluation run models and local benchmark command.
9. Update backend and frontend smoke docs.
