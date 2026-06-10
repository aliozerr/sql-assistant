# Schema Context And Operational Metrics Decisions

This document records the current product and implementation decisions for
schema context selection, stored routine handling, workspace maintenance status,
and latency metrics. It is a follow-up planning note for the cross-database
quality track, not a broad refactor request.

## Why This Exists

SQL Assistant must generate reliable SQL across databases with very different
schema sizes, naming styles, languages, and business concepts. Sending too
little schema context causes the model to guess missing tables or columns.
Sending every table and column for every question can waste tokens, increase
cost, and distract the model.

The system also needs clearer operational reporting. The current maintenance
status and average latency metrics are useful, but easy to misread without
strong labels and per-operation breakdowns.

## Product Decisions

- Do not rely on a fixed maximum-table prompt slice as the only schema strategy.
- Do not always send the full schema for every database and every question.
- Use full schema context for small schemas where token cost is acceptable.
- Use compact schema selection for medium and large schemas.
- Add an expanded retry path when generated SQL references unknown
  tables/columns or validation fails because the schema context was incomplete.
- Keep stored routines as metadata-only context for now.
- Do not encourage stored routine execution until there is a separate read-only
  allowlist and validator policy.
- Rename or clarify workspace maintenance status so it is not confused with
  chat, LLM, or query execution logs.
- Interpret average latency by operation, not only as one global number.

## Anti-Decisions

These options should not be implemented as the default behavior:

- **Always send all metadata.** This works for small schemas, but it does not
  scale cleanly and can make prompts noisy.
- **Always use a separate LLM preflight.** This can improve recall, but it adds
  latency, cost, and another failure point. It should be conditional.
- **Let the model call stored routines just because metadata exists.** Routine
  metadata is useful for understanding the schema, but routine execution needs
  explicit safety policy.
- **Treat one average latency value as product health.** A mixed average across
  SQL generation, answer synthesis, visualization, embeddings, and judge calls
  is not diagnostic enough.

## Schema Context Strategy

### Small Schemas

For small connected databases, the SQL prompt should include the full schema:

- table names
- columns
- data types
- nullability
- primary keys
- foreign keys
- bounded stored routine metadata

The exact threshold can be tuned later, but an initial target is around 12-20
tables depending on column count and token budget.

### Medium And Large Schemas

For larger databases, use a layered retrieval strategy.

1. **Compact catalog**
   - Table names.
   - Optional short table summaries.
   - Key columns.
   - Primary key and foreign key graph.
   - Approximate row counts when available.
   - Routine names and signatures only.

2. **Candidate table selection**
   - Start with deterministic lexical and relationship matching.
   - Include FK-neighbor tables around matched tables.
   - Use an LLM selector only when deterministic confidence is low, the schema
     is large, or the user question uses business language that does not match
     table names directly.

3. **Main SQL prompt**
   - Include full metadata for selected tables.
   - Include FK-neighbor table metadata where needed.
   - Include a minimal global table list so the model knows what other tables
     exist and is less likely to hallucinate.
   - Include selection metadata so traces can explain what context was shown.

4. **Expanded retry**
   - If generated SQL fails validation because of unknown tables or columns,
     retry once with expanded schema context.
   - The retry should include the validation error, originally selected tables,
     and additional likely related tables.
   - The retry must remain bounded and should be visible in pipeline metadata.

## Schema Selection Trace Fields

Add or expose these fields when schema context is selected:

- `schema_context_mode`: `full`, `deterministic_filtered`, `llm_selected`, or
  `expanded_retry`
- `selected_tables`
- `selected_routines`
- `total_table_count`
- `omitted_table_count`
- `selection_confidence`
- `fallback_reason`
- `retry_reason`

These fields make it possible to debug whether a bad answer came from the
model, missing metadata, bad memory reuse, or an execution problem.

## Stored Routine Policy

Stored routines should help the model understand the database, but should not
be treated as safe executable SQL by default.

Current behavior should remain:

- Include bounded routine metadata when relevant.
- Show routine name, type, return type, schema, and parameters.
- Avoid routine bodies unless a future policy explicitly allows them.
- Do not ask the model to call routines directly.
- Reject unsafe side-effecting functions through SQL validation.

Future routine execution requires:

- a read-only routine allowlist,
- dialect-aware validator support,
- clear admin configuration,
- tests for unsafe functions and side effects,
- audit metadata when routine usage is allowed.

## Workspace Maintenance Status

Workspace maintenance status is not a general activity feed. It represents
recent maintenance jobs for a workspace.

It should show records from workspace-scoped maintenance runs such as:

- query memory embedding backfill,
- query memory recommendation or health recalculation,
- stored local benchmark or evaluation runs,
- workspace-scoped audit retention jobs when applicable.

It should not be expected to show:

- normal chat questions,
- normal LLM provider requests,
- visualization planner calls,
- SQL execution traces,
- user feedback events,
- audit log entries,
- global maintenance jobs that do not have a workspace scope.

### UI Clarification

The UI should use clearer naming such as `Recent maintenance jobs` instead of a
generic `Workspace maintenance status` label.

The panel should include:

- task name,
- status,
- started/completed timestamps,
- bounded summary counts,
- sanitized error code/message,
- no secrets,
- no provider keys,
- no database credentials,
- no raw prompt payloads.

## Latency Metrics

The current average latency should be treated as a usage-event average, not an
end-to-end chat latency.

A single global average can hide important differences between:

- SQL generation,
- answer synthesis,
- LLM judge,
- visualization planning,
- embedding calls,
- database query execution,
- full chat request duration.

### Interpretation

An average usage-event latency around 722 ms is not inherently alarming. It is
fast for many remote LLM calls, but it is not enough to diagnose product
performance.

The dashboard should show:

- average latency by operation,
- p50 and p95 latency by operation,
- sample count,
- model/provider breakdown,
- database breakdown,
- full chat end-to-end latency,
- SQL execution latency separately from LLM latency.

Initial rough expectations:

- Simple local database execution should usually be below a few hundred
  milliseconds.
- Remote LLM SQL generation or answer synthesis around 0.7-3 seconds can be
  acceptable depending on model and provider.
- Full chat request latency can be higher when schema context, answer
  synthesis, judge, visualization, and persistence all run.

## Implementation Slices

1. Document this decision record.
2. Add schema context trace metadata to the pipeline response.
3. Add full-schema mode for small databases.
4. Add compact schema catalog generation for larger databases.
5. Add conditional LLM table selection for low-confidence or large-schema
   cases.
6. Add one bounded expanded retry for unknown table/column validation failures.
7. Update SQL generation prompts to explain schema context modes without adding
   database-specific rules.
8. Keep routine context metadata-only and add tests that routine execution is
   not encouraged.
9. Rename or clarify the maintenance status UI and smoke docs.
10. Add per-operation latency metrics and p50/p95 summaries.
11. Add cross-database benchmark cases that prove the selector does not hide
    required tables.

## Acceptance Criteria

- Small schemas can be prompted with complete metadata without manual override.
- Large schemas use bounded selection instead of unbounded full metadata.
- The selected schema context is visible in trace/debug metadata.
- Validation failures caused by unknown tables or columns can trigger one
  expanded retry.
- Expanded retry remains bounded and does not loop.
- The model is not forced to guess when relevant tables were omitted silently.
- Routine metadata is available for understanding but not encouraged as an
  execution path.
- Workspace maintenance status clearly describes recent maintenance jobs only.
- Global jobs do not appear as workspace-scoped jobs unless explicitly linked.
- Latency metrics are split by operation and include sample counts.
- Cross-database benchmarks can detect whether schema selection improves or
  harms result correctness.

## Risks And Follow-Ups

- Conditional LLM table selection can hit provider rate limits if used too
  often. It should be gated by schema size and deterministic confidence.
- Full-schema mode for small databases still needs a token budget because a
  small table count can have many columns.
- Expanded retry can hide prompt problems if overused. Retry rate should be a
  tracked metric.
- Routine metadata may tempt models to use routines. The prompt and validator
  must keep routine execution policy explicit.
- The latency dashboard must avoid mixing unrelated operation types into a
  single health score.

