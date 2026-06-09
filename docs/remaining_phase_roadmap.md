# Remaining Phase Roadmap

This document captures the remaining product roadmap after the Phase 7 LLM
judge foundation and the Phase 8 review-operations planning work. It reconciles
the older Vanna-style architecture notes with the current implementation order
and the latest product decisions.

## Source Documents Reviewed

- `README.md`
- `docs/phase_7_plan.md`
- `docs/phase_8_plan.md`
- `docs/vanna_style_platform_plan.tex`
- `docs/cross_database_quality_plan.md`
- Current project discussion around workspace administration, audit retention,
  product docs, evaluation, metrics, visualization, and MCP deferral

## Current Direction

The platform is now a workspace-scoped SQL assistant with provider/database
connections, schema snapshots, read-only SQL generation and execution, answer
synthesis, query memory, embedding retrieval, user feedback, deterministic
quality signals, and optional non-blocking LLM judge metadata.

The next phases should move in this order:

1. Make review, retention, invitations, docs, and evaluation foundations
   operational.
2. Add visualization through a bounded LLM visualization planner and safe UI
   rendering.
3. Add usage metrics, token tracking, latency tracking, and evaluation dashboards.
4. Measure cross-database correctness, memory benefit, and visualization
   reliability against golden fixtures.
5. Harden workspace administration, production operations, and deployment.
6. Keep MCP optional until exposing the product to external agents becomes an
   explicit product goal.

## Roadmap Summary

| Phase | Theme | Main Outcome |
| --- | --- | --- |
| Phase 8 | Review operations and workspace foundations | Memory review, retention, invitations, product docs, and baseline evaluation are usable. |
| Phase 9 | LLM-guided visualization | Query results can produce validated chart specs and deterministic frontend charts. |
| Phase 10 | Metrics and evaluation observability | Initial token, latency, operation status, provider/model, and benchmark metrics are visible. |
| Phase 11 | Admin and operational hardening | Workspace management, retention scheduling, background jobs, and operational controls mature. |
| Quality track | Cross-database benchmark hardening | Multiple sample databases measure SQL correctness, memory benefit, and chart reliability by model/provider. |
| Phase 12 | Production deployment | The app can run safely on a VPS/cloud setup with backups, monitoring, and deployment docs. |
| Optional later | MCP adapter | Backend capabilities can be exposed as tenant-aware tools if external agent access is needed. |

## Phase 8: Review Operations And Workspace Foundations

### Goal

Turn the quality, feedback, judge, memory, and audit signals into workflows that
humans can operate reliably.

### Scope

- Memory review priority and reason visibility.
- Approved-memory health signals.
- Audit retention runtime path.
- Workspace invitation foundation.
- Product-facing docs surface.
- Evaluation dataset and benchmark foundation.

### Non-Goals

- Automatic memory approval.
- Direct SQL reuse from approved memory.
- Chart generation.
- Full enterprise admin console.
- MCP wrappers.

### Implementation Steps

1. **Memory review priority**
   - Add backend priority/reason computation for candidate and approved
     memories.
   - Expose filters such as approval candidate, needs review, rejection
     candidate, and approved needs review.
   - Show compact reason chips in Memory review.

2. **Approved-memory health**
   - Flag approved memories when schema hash drifts, judge/feedback signals
     become negative, or safety checks warn.
   - Keep status changes manual.
   - Define whether unhealthy approved memories remain retrievable or are
     excluded by policy.

3. **Workspace invitations**
   - Add invitation model with workspace, email, role, hashed token, expiry,
     invited_by, accepted_at, and revoked_at.
   - Existing account flow: invite link, login, accept, role assignment,
     redirect to workspace.
   - New account flow: invite link, registration with invited email, email
     verification, accept, role assignment, redirect to workspace.
   - Prevent cross-workspace token leakage and role escalation.

4. **Minimal workspace members UI**
   - Add a Workspace Settings or Members surface.
   - Owners/admins can invite members and choose member/admin role.
   - Owners can change roles and revoke access.
   - Avoid a broad admin dashboard until the real workflows demand it.

5. **Audit retention**
   - Keep audit logs workspace-scoped and useful, but prevent unbounded growth.
   - Use the existing retention helper as the base for an explicit maintenance
     command or scheduled runtime path.
   - Record a secretless retention summary.
   - Do not prune query memory automatically unless a separate policy exists.

6. **Product docs surface**
   - Add a Docs nav item for product-facing guidance, not internal phase docs.
   - Initial content should explain: connecting providers, connecting
     databases, metadata discovery, asking questions, reviewing memory,
     interpreting SQL trace, and safe usage limits.

7. **Evaluation foundation**
   - Create a golden evaluation dataset with question, dialect, schema fixture,
     expected SQL traits, expected result traits, and difficulty band.
   - Track model/provider under test because SQL quality is model-dependent.
   - Report execution success, result correctness, safety pass rate, answer
     faithfulness, latency, token usage, memory hit rate, and
     judge agreement.

### Acceptance Criteria

- Reviewers can understand why a memory needs approval, rejection, or review.
- Existing and new users can accept workspace invitations safely.
- Workspace roles remain owner/admin/member and are enforced on all sensitive
  routes.
- Audit retention can be run safely and repeatedly.
- Product docs exist in the app as user-facing help.
- Evaluation fixtures can compare different LLM providers/models without
  treating one model as the universal baseline.

### Suggested Commit Slices

1. `Add workspace invitation model and service`
2. `Add workspace member and invitation routes`
3. `Add workspace members UI`
4. `Add memory review health signals`
5. `Add audit retention runtime workflow`
6. `Add product docs surface`
7. `Add baseline query evaluation fixtures`

## Phase 9: LLM-Guided Visualization

### Goal

Turn suitable query results into charts without letting the model generate
unsafe UI code.

Visualization should not be deterministic-only. Deterministic code should
profile the result shape and enforce safety constraints, but a separate LLM
planning call should decide whether a visualization is useful and which chart
spec should be rendered.

### Core Decision

Use a two-layer design:

1. **Deterministic result profiler**
   - Extract row count, column names, inferred column types, cardinality,
     numeric ranges, date/time columns, categorical columns, null density, and
     obvious dimensions/measures.
   - Apply hard bounds: max rows sampled, max columns, max label length, max
     series count, max categories, and safe numeric formatting.

2. **LLM visualization planner**
   - Receives the user question, generated SQL summary, result profile, bounded
     sample rows, and allowed visualization types.
   - Returns a structured JSON chart spec from an allowlist.
   - Never returns HTML, JavaScript, CSS, or arbitrary executable code.

The frontend renders only a backend-validated chart spec using a known chart
library.

### Allowed Initial Visualization Types

- `table`: default fallback and best for wide/detail results.
- `metric`: one or a few KPI values.
- `bar`: categorical comparison and ranked lists.
- `line`: time series or ordered trend.
- `pie` or `donut`: small category share results only, with strict category
  limits.
- `histogram`: distribution of a single numeric field.

Scatter plots, maps, pivot tables, and dashboards can come later.

### Chart Selection Guidance For The Planner

The LLM planner should prefer:

- Table when the user asks for detailed records, all fields, raw rows, or wide
  entity data.
- Metric when the result is one row and one to three numeric measures.
- Bar chart when comparing categories, top-N lists, rankings, counts, sums, or
  grouped totals.
- Line chart when the x-axis is time or an ordered period and the question asks
  for trend/change over time.
- Pie/donut only when there are few categories, a meaningful whole, and no more
  than roughly five to seven slices.
- Histogram when the user asks about distribution, spread, buckets, or
  frequency of a numeric measure.

The planner should return `table` when confidence is low.

### Backend Work

- Add `visualization_planner.md` prompt with a strict JSON output contract.
- Add typed schemas for visualization profile and chart spec.
- Add a service that:
  - profiles execution results,
  - renders the planner prompt,
  - calls the selected or configured LLM provider,
  - parses and validates JSON,
  - rejects unsafe or unsupported specs,
  - falls back to table when invalid.
- Store visualization metadata on assistant messages:
  - planner status,
  - selected chart type,
  - confidence,
  - validation warnings,
  - chart spec hash,
  - fallback reason.
- Add audit metadata for planner status and selected chart type.

### Frontend Work

- Add a chart renderer component for the validated spec.
- Display assistant output with predictable sections:
  - short answer,
  - chart when available,
  - result table,
  - SQL trace.
- Keep SQL trace for generated SQL, safety, memory, judge, and operational
  details. Do not duplicate the result table inside SQL trace.
- Let users switch between Chart and Table when both exist.
- Use horizontal scrolling only inside tables, not across the whole chat
  surface.

### Prompt Contract

The visualization planner should output only JSON:

```json
{
  "status": "chart",
  "chart_type": "bar",
  "confidence": 0.86,
  "title": "Top products by revenue",
  "reason": "The result is a ranked category comparison with one numeric measure.",
  "encoding": {
    "x": {"field": "product_name", "type": "nominal"},
    "y": {"field": "revenue", "type": "quantitative"}
  },
  "sort": {"field": "revenue", "direction": "descending"},
  "limits": {"max_categories": 10}
}
```

Allowed statuses:

- `chart`
- `table_only`
- `not_applicable`
- `error`

### Acceptance Criteria

- Visualization is a separate optional planner call, not mixed into SQL
  generation or answer synthesis.
- Invalid planner output never breaks chat answers.
- The backend validates all chart specs before the frontend sees them.
- The model cannot generate executable frontend code.
- Table fallback works for wide, low-confidence, or unsupported results.
- Chart rendering passes frontend build and tests.

### Suggested Commit Slices

1. `Document visualization planner contract`
2. `Add result profiling service`
3. `Add visualization planner parser and schemas`
4. `Integrate visualization metadata into ask pipeline`
5. `Render validated charts in chat`
6. `Add visualization smoke tests and docs`

## Phase 10: Metrics And Evaluation Observability

### Goal

Make system performance measurable across LLM providers, models, databases,
memory usage, and user workflows.

### Scope

- Token tracking.
- Query latency and execution metrics.
- Evaluation dashboard or reports.
- Provider/model benchmark comparison.
- Memory and judge quality metrics.

### Backend Work

- Add usage event storage:
  - workspace_id,
  - user_id,
  - chat_session_id,
  - provider connection,
  - model,
  - operation type (`sql_generation`, `answer_synthesis`, `llm_judge`,
    `visualization_planner`, `embedding`),
  - input tokens,
  - output tokens,
  - total tokens,
  - duration,
  - status.
- Normalize provider usage metadata where available.
- Store unknown usage as null rather than guessing.
- Add evaluation run models for golden dataset results.
- Add CLI/report commands for repeatable benchmarks.

### Frontend Work

- Add Metrics nav item.
- Show workspace-level summaries:
  - total questions,
  - success/failure rate,
  - average latency,
  - token usage,
  - memory hit rate,
  - judge warning rate,
  - feedback split.
- Add charts for time-based usage.
- Keep raw operational detail in audit logs, not in the metrics overview.

### Evaluation Strategy

Use multiple levels:

1. **CI smoke eval**
   - Small, deterministic fixtures.
   - Fast enough to run frequently.

2. **Local benchmark**
   - Northwind and other sample databases.
   - Compares provider/model configurations.

3. **Nightly or manual regression eval**
   - Larger golden set.
   - Reports accuracy, safety, latency, token usage, and memory benefit.

4. **Production replay eval**
   - Uses anonymized/secretless metadata from real interactions.
   - Never stores credentials or raw sensitive row values.

### Acceptance Criteria

- Usage and evaluation metrics are scoped by workspace.
- Different LLM models can be compared on the same dataset.
- The product can answer whether memory improves SQL generation quality.
- Token visibility exists before broader production rollout.
- Cost estimation stays deferred until explicit provider/model pricing
  configuration exists.

### Cross-Database Quality Follow-Up

`docs/cross_database_quality_plan.md` defines the deeper benchmark track for
Northwind, Pagila/Sakila, Chinook, and optional later databases. That track
should compare executed results rather than exact SQL text, measure memory
uplift versus cold-start behavior, and report visualization success separately
from SQL correctness.

## Phase 11: Admin And Operational Hardening

### Goal

Prepare the product for real teams, operational maintenance, and support.

### Scope

- Workspace administration maturity.
- Background jobs.
- Retention scheduling.
- Operational health checks.
- Supportability and safe admin actions.

### Backend Work

- Add background job runner or scheduled command strategy for:
  - audit retention,
  - embedding backfill,
  - memory health recalculation,
  - evaluation runs,
  - stale invitation cleanup.
- Add admin/audit events for:
  - role changes,
  - invitation lifecycle,
  - retention runs,
  - memory status changes,
  - provider/database changes.
- Add rate limits or abuse guards around expensive routes.
- Add more explicit authorization tests for owner/admin/member boundaries.

### Frontend Work

- Improve Workspace Settings.
- Add role management and invitation states.
- Add operational status surfaces where useful:
  - retention last run,
  - embedding backfill status,
  - evaluation run status.

### Acceptance Criteria

- Workspace owners can manage members without database/manual intervention.
- Maintenance tasks are repeatable, auditable, and safe.
- Expensive LLM/embedding operations have guardrails.
- Support/debug information is available without exposing secrets.

## Phase 12: Production Deployment

### Goal

Make SQL Assistant deployable and maintainable outside local development.

### Scope

- Containerized production setup.
- Environment and secret management.
- Database backup/restore.
- Logging and monitoring.
- Deployment documentation.

### Work

- Add production Dockerfile(s) and compose examples.
- Document environment variables by deployment tier.
- Add health checks for API, database, migrations, and embedding endpoint.
- Add backup and restore scripts for internal Postgres.
- Add migration runbook.
- Add basic observability:
  - structured application logs,
  - request IDs,
  - error rates,
  - latency,
  - job status.
- Define deployment target:
  - VPS/Docker Compose first,
  - managed Postgres later if needed,
  - cloud provider-specific deployment only after product requirements are
    clearer.

### Acceptance Criteria

- A fresh production-like environment can be provisioned from docs.
- Migrations can be applied safely.
- Backups can be created and restored.
- Secrets are not committed or logged.
- API and frontend can be updated with a documented rollback path.

## Optional Later: MCP Adapter

MCP is useful when SQL Assistant should expose its capabilities to external
agents or tool clients. It can wrap existing backend services such as schema
lookup, memory search, SQL validation, read-only execution, and visualization
planning.

MCP is not part of the active roadmap because the current product goal is a web
application for human users, not an agent-facing tool platform.

If MCP becomes necessary later:

- Treat it as an adapter layer, not a place for new business logic.
- Reuse existing backend service boundaries.
- Require tenant, user, workspace, database connection, and session context for
  every tool call.
- Audit all tool calls with secretless metadata.
- Do not expose credential material or unbounded query execution.

## Explicitly Deferred Automation

These should remain deferred until evaluation and review metrics show enough
confidence:

- Automatic memory approval.
- Direct SQL reuse or adaptation from approved memory.
- Blocking LLM judge gates.
- Fully automatic chart selection without backend validation.
- Broad admin dashboards before the invitation/member workflows are proven.

## Roadmap Exit Criteria

The product is close to the intended platform shape when:

- A team owner can invite users, assign roles, and control workspace access.
- Users can connect providers/databases and ask natural-language questions.
- Answers are grounded in validated read-only SQL and bounded execution.
- Approved memory improves similar future questions measurably.
- Judge, feedback, safety, and evaluation signals guide review decisions.
- Suitable results can be visualized through validated chart specs.
- Token, latency, and quality metrics are visible.
- Audit retention and operational maintenance are safe and repeatable.
- Deployment docs cover setup, migration, backup, monitoring, and rollback.
