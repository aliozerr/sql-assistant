# Phase 10 Judge Review Handoff

This document captures the multi-judge review result for the Phase 10 Metrics
and Evaluation Observability branch. It is intended as a direct continuation
guide for a future Codex session if the current account or context limit is
exhausted.

## Current State

- Repository: `/Users/aliozer/Documents/sql-assistant`
- Current branch during review: `feature/metrics-observability`
- Do not work directly on `main`.
- Do not push unless explicitly asked.
- Keep `.env`, `.DS_Store`, provider keys, DB credentials, SMTP secrets, and
  local-only artifacts out of git.
- `docs/codex_handoff.md` is local-only unless the user explicitly says
  otherwise.
- `docs/phase_11_plan.md` was newly created after Phase 10 work and may still
  be untracked.

Recent Phase 10 commits at review time:

- `91d9a10 Clarify visualization planner rate limits`
- `e64f8be Repair invalid visualization planner JSON`
- `48789ca Align roadmap with deferred cost metrics`
- `74a873e Add evaluation benchmark run foundation`
- `08ca7df Update metrics smoke checks`
- `6faa40a Defer metrics cost estimation`
- `b612863 Add metrics dashboard view`
- `0497d24 Add workspace metrics summary API`
- `f1d46f1 Record query memory embedding usage`
- `053978f Record optional LLM usage events`
- `23438e0 Record query LLM usage events`
- `0279cf1 Normalize LLM token usage metadata`
- `ba39d4f Add usage event storage`
- `3e942d5 Document metrics observability plan`

Last known broad verification before the judge review:

- `uv run pytest` passed.
- `uv run ruff check .` passed.
- `uv run mypy src tests` passed.
- `npm --prefix frontend run build` passed with the existing large chunk
  warning.
- `npm --prefix frontend run test` passed.
- `uv run alembic heads` showed `0021_evaluation_runs (head)`.
- `uv run alembic upgrade head` passed on the local machine.
- `uv run sql-assistant-benchmark --embedding-provider fake --embedding-dimensions 4`
  produced a JSON report.

Important caveat: these passing checks do not cover all judge findings below.

## Judge Panel Setup

The user requested:

- 3 main judges, each specialized in different areas.
- Each main judge backed by 3 mini sub-reviewers.
- Review criteria:
  - security issue
  - code quality
  - bugs
  - race
  - test flakiness
  - maintainability

The review was performed read-only. No code changes were made by the judges.

## Overall Verdict

Phase 10 is **not PR-ready yet**.

The feature is coherent and many tests pass, but the judge panel found several
blockers that affect security, data integrity, migration reliability, metrics
correctness, and UI trustworthiness.

The highest-priority blockers are:

1. Production config still fails open for blank/short secrets and default/local
   DB URLs.
2. SQL validator still allows side-effecting SELECT functions.
3. Fresh PostgreSQL migrations may fail because `gen_random_uuid()` is used
   without declaring `pgcrypto`.
4. Chat ask flow has a transaction boundary that can leave orphan user turns
   and can roll back usage telemetry.
5. Invitation creation still has a membership race.
6. Metrics telemetry semantics can overstate SQL generation success and omit
   cold-start embedding events.
7. Token totals are undercounted when providers omit `total_tokens`.
8. Metrics UI can show stale or misleading error/empty states.
9. Phase 10 docs still promise more metrics than the implementation exposes,
   unless intentionally re-scoped.

## Must Fix Before PR

### 1. Production Config Is Still Fail-Open

Files:

- `src/sql_assistant/core/config.py`
- `src/sql_assistant/auth/security.py`
- `src/sql_assistant/core/crypto.py`
- `src/sql_assistant/db/session.py`

Problem:

- `Settings.require_non_default_secrets_outside_development()` rejects only the
  literal placeholder `change-me-before-use`.
- Blank or very short `JWT_SECRET_KEY` and `FERNET_KEY` can pass in production.
- `DATABASE_URL` has a localhost default:
  `postgresql+psycopg://postgres:postgres@localhost:5432/sql_assistant`.
- The engine is created from settings at import time.

Impact:

- Production may boot with weak token signing and weak secret encryption.
- A missing or misnamed `DATABASE_URL` may silently point to local/default DB.

Fix guidance:

- Outside `local`, `development`, and `test`, reject:
  - blank secrets
  - secrets below a clear minimum length
  - the literal placeholder
  - default/local DB URLs
- Add tests in `tests/test_config.py` for:
  - blank JWT secret rejected in production
  - short JWT secret rejected in production
  - blank Fernet key rejected in production
  - short Fernet key rejected in production
  - default/local `DATABASE_URL` rejected in production
  - valid production config accepted

Suggested verification:

```bash
uv run pytest tests/test_config.py
uv run ruff check src/sql_assistant/core/config.py tests/test_config.py
uv run mypy src tests
```

### 2. SQL Validator Allows Side-Effecting Functions

Files:

- `src/sql_assistant/sql/validator.py`
- `src/sql_assistant/platform/query_memory_service.py`
- `src/sql_assistant/platform/query_pipeline_service.py`

Problem:

- Validator is denylist-based.
- It misses side-effecting functions such as:
  - `nextval(...)`
  - `set_config(...)`
- A query can pass as read-only while mutating sequence/session state.
- Validated successful SQL can become query-memory candidate data and later
  influence future SQL generation.

Impact:

- The read-only SQL boundary can be bypassed.
- Unsafe SQL can be stored and reused through memory.

Fix guidance:

- Add a stronger denylist immediately for PostgreSQL/MySQL/SQLite known
  side-effecting functions.
- Include sequence, session-state, lock, advisory lock, file, network, admin,
  replication, and sleep functions.
- Longer-term: consider dialect-aware allowlisting or an AST policy that only
  permits safe expression categories.

Minimum regression tests in `tests/test_sql_validator.py`:

- `SELECT nextval('seq')` rejected.
- `SELECT setval('seq', 1)` rejected.
- `SELECT set_config('search_path', 'public', false)` rejected.
- existing safe aggregate/select tests still pass.

Suggested verification:

```bash
uv run pytest tests/test_sql_validator.py tests/test_query_pipeline_service.py
uv run ruff check src/sql_assistant/sql/validator.py tests/test_sql_validator.py
uv run mypy src tests
```

### 3. Migrations Depend On `pgcrypto` Without Declaring It

Files:

- `migrations/versions/0020_usage_events.py`
- `migrations/versions/0021_evaluation_runs.py`
- `src/sql_assistant/db/base.py`

Problem:

- New tables use `gen_random_uuid()` as a server default.
- There is no migration that creates `pgcrypto`.
- A clean PostgreSQL cluster may fail on `alembic upgrade head` unless the
  extension happens to exist already.

Impact:

- Fresh install/CI/prod migration can fail.

Fix options:

1. Add an explicit migration before these table creations:

   ```sql
   CREATE EXTENSION IF NOT EXISTS pgcrypto;
   ```

2. Or remove the DB-side UUID server defaults and rely on ORM-side UUID
   generation already used by the shared model mixin.

Recommendation:

- Prefer the smaller and safest migration-compatible fix for this project.
- If keeping `gen_random_uuid()`, add an extension migration with a compact
  revision id and run Alembic checks.

Suggested verification:

```bash
uv run alembic heads
uv run alembic upgrade head
uv run pytest tests/test_platform_models.py tests/test_usage_event_service.py tests/test_evaluation_run_service.py
```

### 4. Chat Ask Flow Transaction Boundary Can Leave Orphan Turns

Files:

- `src/sql_assistant/api/routes/chat_messages.py`
- `src/sql_assistant/platform/query_pipeline_service.py`
- `tests/test_chat_message_routes.py`

Problem:

- The route commits the user message before the pipeline runs.
- Assistant message, audit rows, memory candidate, and usage rows are committed
  later.
- If the pipeline or later persistence fails unexpectedly, the DB can keep a
  user message without an assistant response or audit trail.
- Usage events staged in the later transaction can also roll back and undercount
  attempts.

Impact:

- Chat history can become inconsistent.
- Metrics can undercount failed attempts.
- Existing tests appear to encode or tolerate the current split.

Fix guidance:

- Decide intended contract:
  - fully atomic ask flow; or
  - explicitly persist a failed-turn assistant response and usage/audit event.
- Avoid a raw early commit that leaves the conversation half-written.
- Use `flush()` if the user message id is needed before final commit.
- Add regression tests for pipeline failure after user message creation.

Suggested verification:

```bash
uv run pytest tests/test_chat_message_routes.py tests/test_query_pipeline_service.py tests/test_usage_event_service.py
```

### 5. Invitation Creation Race Can Leave Active Invite For Existing Member

Files:

- `src/sql_assistant/platform/workspace_invitation_service.py`
- `src/sql_assistant/platform/models.py`
- `migrations/versions/0019_invitation_active_idx.py`
- `tests/test_workspace_routes.py`

Problem:

- Invite creation checks membership with a read-before-insert pattern.
- A concurrent membership insert or invitation accept can happen after the
  check and before invite flush/commit.
- The active-invite partial unique index only prevents duplicate active invites,
  not active invite for an existing member.

Impact:

- Workspace invitation invariants can be violated under concurrency.

Fix guidance:

- Serialize invitation creation against membership creation for the same
  workspace/email/user.
- Options:
  - lock the relevant user/membership/workspace rows and re-check inside the
    critical section;
  - use a DB-level invariant if practical;
  - use PostgreSQL advisory lock keyed by workspace/email for invite lifecycle.
- Add a real-DB concurrency test if possible. SQLite will not exercise
  `FOR UPDATE` correctly.

Suggested verification:

```bash
uv run pytest tests/test_workspace_routes.py
uv run pytest tests/test_platform_service.py
```

### 6. Metrics Telemetry Semantics Are Incorrect Or Incomplete

Files:

- `src/sql_assistant/platform/query_pipeline_service.py`
- `src/sql_assistant/platform/metrics_service.py`
- `tests/test_query_pipeline_service.py`
- `tests/test_metrics_service.py`

Problems:

- `sql_generation` usage event is recorded as `SUCCEEDED` immediately after the
  provider returns.
- Later parse, no-SQL, validation, or execution failures still leave the SQL
  generation event as success.
- `_embedding_usage_status()` returns `None` for `no_embedding`, so cold-start
  workspaces emit no embedding usage event.

Impact:

- Metrics success rate can be inflated.
- Memory/embedding observability has the wrong denominator.
- Phase 10 dashboard can mislead users.

Fix guidance:

- Make the usage-event contract explicit:
  - Is `sql_generation` provider transport success, or usable SQL success?
  - If provider transport success, add separate parse/validation/execution
    outcome metrics.
  - If usable SQL success, delay event creation or update status after outcome.
- Emit `SKIPPED` embedding events for `no_embedding` with bounded metadata and
  error code such as `no_embedding`.
- Add tests for parse failure, no-SQL, validation failure, execution failure,
  and no-approved-memory cold start.

Suggested verification:

```bash
uv run pytest tests/test_query_pipeline_service.py tests/test_metrics_service.py tests/test_usage_event_service.py
```

### 7. Token Totals Are Undercounted

Files:

- `src/sql_assistant/llm/client.py`
- `tests/test_llm_client.py`

Problem:

- OpenAI-compatible and Google usage parsing returns `total_tokens=None` when
  provider omits `total_tokens`, even if input and output counts are present.
- Anthropic branch already sums input/output.

Impact:

- Usage events and metrics dashboard can undercount total token usage.

Fix guidance:

- For OpenAI-compatible, Groq, OpenAI, and Google parsing, use provider total if
  present; otherwise derive total from input + output when both are known.
- Add tests where prompt/input and completion/output counts exist but provider
  total is absent.

Suggested verification:

```bash
uv run pytest tests/test_llm_client.py tests/test_usage_event_service.py tests/test_metrics_service.py
```

### 8. Metrics UI Can Show Stale Data Or Blank Failure Shells

Files:

- `frontend/src/App.tsx`
- `frontend/src/MetricsDashboard.tsx`
- `frontend/src/ChatSessionShell.test.ts` is unrelated; add or extend metrics
  UI tests separately.

Problem:

- `loadMetrics()` clears `metricsError` but does not clear `metricsSummary` when
  refresh fails.
- Dashboard renders KPI cards and chart containers even when `error` is set.
- A real API failure can look like stale-but-current data or an empty workspace.

Impact:

- User may trust stale metrics.
- Error state is visually ambiguous.

Fix guidance:

- Clear `metricsSummary` on failed loads, or track summary freshness explicitly.
- In `MetricsDashboard`, render a dedicated error state when `error` exists.
- Render empty-state copy only when there is no error and no summary.
- Add frontend tests for:
  - failed refresh clears or hides stale summary
  - error state does not render chart shells
  - empty state appears only when there is no error

Suggested verification:

```bash
npm --prefix frontend run test
npm --prefix frontend run build
```

### 9. Phase 10 Scope Mismatch

Files:

- `docs/phase_10_plan.md`
- `docs/remaining_phase_roadmap.md`
- `docs/backend_smoke_test.md`
- `docs/frontend_smoke_test.md`
- `src/sql_assistant/platform/metrics_service.py`
- `frontend/src/MetricsDashboard.tsx`

Problem:

- Phase 10 docs still promise:
  - total questions
  - memory hit rate
  - judge warning rate
  - feedback split
  - broader trend charts
- Current implementation exposes an initial event/status/operation/model/daily
  usage summary.

Impact:

- The branch may be considered incomplete against its own plan.
- Tests and smoke docs validate a narrower story than the roadmap promises.

Fix options:

1. Finish the missing metrics before PR.
2. Or explicitly re-scope Phase 10 as an initial metrics/observability slice,
   then move missing KPIs/charts to Phase 11 or a follow-up plan.

Recommendation:

- If PR scope should stay small, re-scope docs honestly and create a follow-up
  checklist for missing KPIs.
- If Phase 10 must fully match the current plan, implement the missing KPIs and
  tests before PR.

## Defer / Follow-Up Findings

These are real but can likely wait unless the PR scope explicitly covers them.

### Metrics Endpoint Scalability

Files:

- `src/sql_assistant/platform/usage_event_service.py`
- `src/sql_assistant/platform/metrics_service.py`

Issue:

- Metrics summary loads all workspace usage events into Python and aggregates
  there.

Follow-up:

- Add SQL-side aggregation, bounded time ranges, caching, or rollups.

### Evaluation Run Idempotency

Files:

- `src/sql_assistant/platform/evaluation_run_service.py`
- `src/sql_assistant/evaluation/benchmark.py`
- `src/sql_assistant/platform/models.py`

Issue:

- Benchmark storage blindly inserts a new row on every run.
- Retry/interruption can duplicate logical runs.

Follow-up:

- Add stable run id/idempotency key and uniqueness/upsert behavior.

### Workspace Enumeration Oracle

Files:

- `src/sql_assistant/api/routes/metrics.py`
- `src/sql_assistant/api/routes/workspace_common.py`
- other admin routes with lookup-then-authorize pattern

Issue:

- Authenticated outsider can distinguish existing workspace UUID (`403`) from
  missing UUID (`404`).

Follow-up:

- Add a member-scoped `get_workspace_or_hide` helper or normalize unauthorized
  and missing behavior where desired.

### Metadata Secretlessness Is Convention-Based

Files:

- `src/sql_assistant/platform/audit_service.py`
- `src/sql_assistant/platform/usage_event_service.py`
- `src/sql_assistant/api/routes/audit_logs.py`

Issue:

- Arbitrary JSON metadata is accepted and later exposed.
- Current tests prove some call sites redact, not that the layer enforces
  redaction globally.

Follow-up:

- Centralize metadata allowlisting or redaction helpers.

### Stale Handoff Docs

Files:

- `docs/project_handoff.md`
- `docs/codex_handoff.md`

Issue:

- Some handoff content references older phases/branches.
- `docs/codex_handoff.md` is local-only and may contain stale Phase 10 cost
  references.

Follow-up:

- Refresh or quarantine stale handoff docs.
- Do not commit `docs/codex_handoff.md` unless user explicitly asks.

## Recommended Fix Order

Use small commits. Do not combine all fixes into one large patch.

1. Production config fail-closed.
2. SQL validator side-effecting function hardening.
3. Migration UUID/`pgcrypto` fix.
4. Chat ask transaction/usage rollback semantics.
5. Token total derivation.
6. Metrics telemetry semantics:
   - SQL generation outcome correctness
   - embedding `no_embedding` skipped events
7. Metrics UI error/stale-state fix.
8. Invitation creation race.
9. Phase 10 docs/smoke re-scope or missing KPI completion.
10. Defer-list follow-ups as separate Phase 11/operational hardening work.

## Suggested First Prompt For Next Account

Paste this into the next Codex session:

```text
We are continuing the SQL Assistant project at /Users/aliozer/Documents/sql-assistant.

Before editing, read:
- AGENTS.md
- /Users/aliozer/.codex/skills/sql-assistant-collaboration/SKILL.md
- README.md
- docs/phase_10_plan.md
- docs/remaining_phase_roadmap.md
- docs/phase_10_judge_review_handoff.md
- docs/backend_smoke_test.md
- docs/frontend_smoke_test.md

Then inspect live state:
- git status --short --branch
- git log --oneline --decorate -15
- uv run alembic heads

Workflow:
- Do not work directly on main.
- Do not push unless explicitly asked.
- Keep changes small and reviewable.
- Before editing files, explain what you will change and why.
- After each meaningful step, summarize touched files, behavior impact, and verification.
- Do not commit docs/codex_handoff.md unless explicitly asked.
- Do not commit .env, .DS_Store, provider keys, DB credentials, SMTP secrets, or local-only artifacts.
- Use uv for Python dependency changes. Do not manually edit requirements*.txt.
- Add/update tests for written functions.

Current branch is expected to be feature/metrics-observability.

The judge panel found Phase 10 is not PR-ready. Start fixing blockers in this order:
1. Production config fail-closed for blank/short JWT_SECRET_KEY, FERNET_KEY, and default/local DATABASE_URL outside local/development/test.
2. SQL validator hardening for side-effecting functions such as nextval, setval, set_config and similar admin/session/sequence functions.
3. Migration reliability for gen_random_uuid/pgcrypto or remove DB-side UUID server defaults.
4. Chat ask transaction boundary and usage rollback semantics.
5. Token total derivation in LLM client when providers omit total_tokens but provide input/output counts.
6. Metrics telemetry semantics for SQL generation failures and no_embedding skipped events.
7. Metrics UI stale/error-state fix.
8. Invitation creation race.
9. Phase 10 docs/scope reconciliation.

Do not start broad refactors. Fix one slice at a time with focused tests.
```

## Commands To Run After Fix Slices

Use focused checks per slice first, then full checks before PR.

Focused examples:

```bash
uv run pytest tests/test_config.py
uv run pytest tests/test_sql_validator.py tests/test_query_pipeline_service.py
uv run pytest tests/test_llm_client.py tests/test_usage_event_service.py tests/test_metrics_service.py
uv run pytest tests/test_chat_message_routes.py tests/test_query_pipeline_service.py
uv run pytest tests/test_workspace_routes.py
npm --prefix frontend run test
npm --prefix frontend run build
```

Full pre-PR checks:

```bash
uv run pytest
uv run ruff check .
uv run mypy src tests
uv run alembic heads
uv run alembic upgrade head
npm --prefix frontend run build
npm --prefix frontend run test
git diff --check
git status --short --branch
```

## Notes For Future Reviewer

- Groq visualization `HTTP 429` is a provider rate-limit condition, not a chart
  renderer bug. Recent commits made the fallback message cleaner and added
  invalid JSON repair retry.
- Cost estimation is intentionally deferred until explicit provider/model
  pricing config exists.
- Metrics currently use event-level aggregates. If Phase 10 remains scoped to
  an initial metrics slice, update docs to say so. If not, implement missing
  question-level, memory, judge, and feedback metrics before PR.
- Treat passing tests as necessary but not sufficient; several judge findings
  are untested behavioral gaps.
