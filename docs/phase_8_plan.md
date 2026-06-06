# Phase 8 Plan

This document defines the Phase 8 scope after the Phase 7 LLM judge foundation.

Phase 7 added an optional, non-blocking LLM judge, judge metadata in the query
pipeline, judge-aware memory recommendations, frontend trace visibility, and
local judge evaluation fixtures. Phase 8 should not jump straight to automatic
approval or chart generation. The next safe step is to make judge, feedback,
memory, and audit signals operational enough that future automation can be
trusted.

## Source Documents Reviewed

- `README.md`
- `docs/frontend_backlog.md`
- `docs/phase_6_plan.md`
- `docs/phase_7_plan.md`
- `docs/phase_7_llm_judge_adr.md`
- Recent git history for Phase 7 judge, frontend trace, and UI refresh commits
- Current working tree after Phase 7 stabilization fixes

The older Vanna-style plan points toward visualization and automatic learning,
but the current project has intentionally kept approval manual. Phase 8 should
close the gap between "we collect signals" and "reviewers can reliably act on
signals" before adding automation.

Scope expansion after planning:

- Workspace invitation and role-assignment management is included in Phase 8
  because multi-user workspace operation is a prerequisite for real review
  workflows. Owner/admin users can invite users as `member` or `admin`; `owner`
  remains non-invitable.

## Current Post-Phase-7 State

Implemented:

- Workspace-scoped chat with persisted user and assistant messages.
- SQL generation, validation, bounded execution, answer synthesis, and trace
  metadata.
- Cached schema/routine snapshots and approved-memory examples for SQL
  generation.
- Query memory candidate capture, manual candidate/approved/rejected review,
  embeddings, pgvector retrieval, and retrieval evaluation.
- Deterministic `query_safety` and `quality_judge` metadata.
- User feedback for assistant answers.
- Advisory memory recommendations using deterministic signals, user feedback,
  and LLM judge output when available.
- Optional, non-blocking LLM judge with bounded secretless inputs.
- SQL trace visibility for generated SQL, memory/history/safety/quality/judge
  context, feedback controls, and result-table presentation.
- Local audit-log pruning helper and secretless audit metadata.

Still intentionally not implemented:

- Automatic memory approval.
- Direct SQL reuse or execution from approved memory.
- Production judge analytics dashboard.
- Visualization/chart spec generation.
- MCP server wrappers.
- Scheduled maintenance orchestration.

## Phase 8 Goal

Turn the accumulated quality signals into an operational review and maintenance
layer.

Phase 8 should answer these questions:

1. Which memories need human attention first?
2. Why did a candidate receive its recommendation?
3. Which approved memories became risky after schema, judge, or feedback
   changes?
4. Are judge and recommendation thresholds performing well enough to consider
   future automation?
5. Can the platform retain audit/query-memory data safely without unbounded
   growth?

The goal is not to approve memories automatically. The goal is a trustworthy
review workflow and observable quality loop.

## Phase 8 Non-Goals

Do not include these unless the phase is explicitly re-scoped:

- Direct SQL reuse from memory.
- Automatic candidate approval as the default path.
- Blocking user answers on LLM judge status.
- Chart or visualization generation.
- Full admin console for all tenants.
- MCP wrappers.
- Broad visual redesign.
- Automatic invitation acceptance without explicit login/register handling.

## Operating Principles

- Manual review remains the final authority.
- Judge and recommendation outputs are advisory.
- Every recommendation should expose enough evidence for a reviewer to agree or
  disagree.
- Negative feedback must never silently delete or rewrite memory.
- Runtime maintenance should be explicit, auditable, and safe to run more than
  once.
- Review and maintenance APIs must preserve workspace isolation.

## Phase 8 Implementation Steps

### Step 1: Review Queue Contract

Purpose:

- Make memory review more actionable than a flat candidate list.

Backend:

- Add a review-priority computation for query memory candidates and approved
  memories.
- Include evidence fields such as recommendation, judge status/score, safety
  warnings, feedback summary, schema hash match, execution status, and age.
- Add filters for `needs_review`, `approval_candidate`, `rejection_candidate`,
  and `approved_needs_review`.
- Keep the existing candidate status model unchanged.

Frontend:

- Add review filters and compact reason chips to Memory review.
- Show why a memory is recommended for approval/rejection/review.

Tests:

- Priority computation is deterministic.
- Cross-workspace memories never leak.
- Existing candidate list behavior remains compatible.

### Step 2: Approved Memory Health Checks

Purpose:

- Detect approved examples that may no longer be safe or useful.

Backend:

- Add a service that evaluates approved memories against the current schema
  snapshot/hash and feedback/judge signals.
- Mark approved memories as "healthy", "stale_schema", "negative_feedback",
  or "judge_warning" in review metadata without changing status automatically.
- Exclude unhealthy approved memories from retrieval only when the policy is
  explicit and tested.

Frontend:

- Surface approved-memory health in Memory review.

Tests:

- Schema hash drift is detected.
- Negative feedback creates review pressure without deleting approved memory.
- Retrieval policy remains conservative and predictable.

### Step 3: Recommendation Calibration Report

Purpose:

- Avoid tuning thresholds by intuition.

Backend/CLI:

- Extend evaluation tooling to report recommendation outcomes, not only memory
  retrieval or judge parsing.
- Add fixtures for clear approve, needs-review, and reject cases.
- Report false allow, false reject, warning count, and average score by signal.

Docs:

- Document the initial threshold policy and what evidence is required before
  thresholds change.

Verification:

```bash
uv run sql-assistant-evaluate-memory --top-k 5
uv run sql-assistant-evaluate-judge
```

### Step 4: Audit And Retention Runtime Path

Purpose:

- Move audit/query-memory retention from helper-only behavior toward an explicit
  operational path.

Backend:

- Add a maintenance command or safe endpoint for audit retention.
- Make it idempotent and bounded.
- Record retention summary metadata without storing sensitive payloads.
- Decide whether query-memory candidate pruning is in scope or remains manual.

Tests:

- Retention deletes only old scoped records.
- Retention can be re-run safely.
- Approved memories are not pruned accidentally.

### Step 5: Memory Review UX Polish

Purpose:

- Reduce reviewer fatigue before adding automation.

Frontend:

- Improve Memory review density and scanability.
- Add clear states for loading, empty, error, and stale data.
- Add copyable SQL and compact metadata sections.
- Keep existing API wiring and behavior intact.

Tests:

- Frontend tests cover filters and recommendation rendering.
- Build passes.

### Step 6: Phase 8 Documentation And Smoke Coverage

Purpose:

- Keep handoff and local validation usable.

Docs:

- Update `README.md` only for stable user/developer-facing behavior.
- Update `docs/backend_smoke_test.md` for review queue and maintenance checks.
- Update `docs/frontend_smoke_test.md` for Memory review workflow.
- Add closure notes to this document.

Verification:

```bash
uv run pytest
uv run ruff check src tests migrations
uv run mypy src tests
npm --prefix frontend test
npm --prefix frontend run build
uv run alembic heads
uv run alembic upgrade head
```

### Step 7: Workspace Invitation Management

Purpose:

- Let workspace owners/admins invite collaborators with explicit roles before
  memory review and operational workflows become team-owned.

Backend:

- Add workspace invitation persistence with hashed tokens, expiration, accepted
  and revoked states.
- Add owner/admin-only create/list/revoke endpoints.
- Add public token lookup and authenticated accept endpoints for the later
  onboarding UI.
- Keep raw invitation tokens out of list responses and audit logs.

Frontend:

- Add a Workspace access section for owners/admins.
- Let admins create invites by email and selected role (`member` or `admin`).
- Show the one-time invitation link immediately after creation.
- List invitations and allow pending invitations to be revoked.
- Add the public accept-invite UI flow that handles both existing-account and
  new-account users, then redirects into the accepted workspace.

## Recommended Commit Slices

1. `Document Phase 8 review operations plan`
   - Phase plan and workflow rules.

2. `Add memory review priority signals`
   - Backend priority service, schemas, and tests.

3. `Surface memory review reasons`
   - Frontend filter/reason UI and tests.

4. `Add approved memory health checks`
   - Health service, metadata updates, and retrieval policy tests.

5. `Add recommendation calibration fixture`
   - Evaluation command or fixture extension plus docs.

6. `Add audit retention runtime path`
   - Maintenance command/endpoint and retention tests.

7. `Add workspace invitation management`
   - Backend invitation model/API, admin UI, and invitation tests.

8. `Refresh smoke docs`
   - README and smoke checklist updates.

## Acceptance Criteria

Phase 8 can be considered complete when:

- Reviewers can see why a memory candidate needs approval, rejection, or review.
- Approved memories have visible health/staleness signals.
- Recommendation policy is deterministic, tested, and documented.
- Judge and feedback signals remain advisory only.
- No automatic approval path is introduced.
- Retention has an explicit safe runtime path or a documented deferral.
- Memory review UI handles loading, empty, error, and filtered states cleanly.
- Backend and frontend verification passes.
- Alembic revision IDs remain 32 characters or fewer and migrations apply
  cleanly to local Postgres.

## Risks And Decisions

- **Reviewer overload:** Too many badges can be as bad as no signal. Keep review
  reasons compact and ranked.
- **False automation pressure:** A strong recommendation is not approval. Keep
  status changes explicit.
- **Schema drift:** Approved memories can become stale after metadata changes;
  health checks should flag this before retrieval becomes risky.
- **Judge drift:** Prompt or provider changes can change scores. Calibration
  fixtures should run before threshold changes.
- **Retention mistakes:** Maintenance paths must be idempotent and must never
  prune approved memory by accident.

## Phase 8 Completion Notes

Completed in `feature/review-operations`:

- Workspace invitation management with owner/admin create, list, revoke, public
  lookup, and authenticated accept flows.
- Frontend Workspace access UI with explicit `member`/`admin` role selection,
  one-time invitation link display, pending invitation revocation, and
  invite-aware login/register routing.
- Invitation links require the signed-in account email to match the invited
  email; otherwise the frontend asks the current user to sign out and continue
  with the invited account.
- Workspace LLM provider and database connections remain admin-managed shared
  resources. Members can use existing workspace connections in chat, but cannot
  create, update, test, or delete them.
- Memory review queue filters for approval candidates, review-needed memories,
  rejection candidates, and approved memories that need attention.
- Approved-memory health signals for healthy, stale schema, negative feedback,
  judge warning, quality warning, safety warning, and unknown states.
- Deterministic recommendation calibration reporting through the memory
  evaluation command.
- Memory review polish for filter density, scanability, detail sections,
  copyable SQL, loading, empty, and error states.
- Audit retention smoke coverage for the explicit maintenance command.
- README plus backend/frontend smoke coverage for invitations, memory review,
  and retention checks.

Operational decisions:

- Manual review remains the only path that changes memory status.
- Approved-memory health and recommendation signals are advisory; they do not
  delete, rewrite, or automatically disable memories.
- Audit retention has an explicit maintenance command and smoke coverage.
  Scheduling that command is an operations/deployment concern deferred beyond
  this phase.
- Query-memory pruning remains deferred because approved examples are product
  knowledge, not ordinary short-lived logs.
- Local SQLite database paths are treated as development/demo convenience, not
  a production collaboration model, unless the file is available on the backend
  host.

## Deferred Beyond Phase 8

- Automatic memory approval with guardrails.
- Direct SQL reuse/adaptation from approved memories.
- Visualization/chart spec generation.
- MCP wrappers.
- Production analytics dashboard for judge/recommendation trends.
- Product documentation surface inside the app.
- Metrics dashboard for token usage, model performance, latency, and cost.
