# Phase 10 Plan: Metrics And Evaluation Observability

Phase 10 makes SQL Assistant measurable across providers, models, workspaces,
chat workflows, memory usage, judge results, query latency, token usage, and
estimated cost.

## Goal

Create workspace-scoped observability that can answer:

- Which providers and models are used most?
- How many queries succeed or fail?
- Where does latency come from?
- How many tokens are consumed per operation?
- What is the estimated cost when provider usage data is available?
- Does memory retrieval improve SQL generation quality?
- How often do safety, quality, judge, or visualization steps warn or fail?

Metrics must be useful for product decisions without exposing credentials,
provider keys, database secrets, or sensitive result row values.

## Scope

Phase 10 includes:

- Usage event storage for measured operations.
- Provider usage normalization when token metadata is available.
- Query pipeline instrumentation.
- Workspace-level metrics summary endpoints.
- Frontend Metrics navigation and dashboard.
- Charts for usage, cost, latency, success rate, feedback, memory, and judge
  signals.
- Evaluation run foundations for provider/model benchmarking.

Phase 10 does not need to build a full analytics warehouse or production-grade
billing system. Unknown token and cost values must remain `null` rather than
being guessed.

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
- `estimated_cost_usd`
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
   - total questions
   - success rate
   - failure rate
   - average latency
   - token usage
   - estimated cost
   - memory hit rate
   - judge warning rate
   - feedback split
3. Add charts:
   - token usage over time
   - estimated cost over time
   - average latency over time
   - success versus failure over time
   - operation type breakdown
   - provider/model comparison
   - feedback split
   - memory hit rate trend
4. Keep raw operational details in audit logs or detailed traces, not in the
   Metrics overview.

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
   - Reports accuracy, safety, latency, cost, memory usage, and warning rate.

4. Production replay eval
   - Uses anonymized and secretless metadata only.
   - Never stores credentials or raw sensitive result values.

## Acceptance Criteria

- Metrics are scoped by workspace.
- Usage events never store provider keys, database credentials, or raw sensitive
  row values.
- Token and cost values are stored only when available or configured; unknown
  values remain `null`.
- Different LLM providers and models can be compared on the same evaluation
  dataset.
- The product can report whether memory retrieval correlates with better SQL
  quality and fewer warnings.
- Query latency is visible by operation type.
- Frontend Metrics charts render from backend summaries rather than raw audit
  logs.
- Tests cover usage event storage, provider usage normalization, and workspace
  scoping.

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
