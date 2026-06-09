# Phase 11 Plan: Admin And Operational Hardening

Phase 11 prepares SQL Assistant for real team administration and repeatable
operations without turning the project into a full production deployment slice.

## Goal

Make workspace administration, maintenance tasks, and support diagnostics safe
enough for day-to-day team use.

Phase 11 should answer:

- Can owners/admins manage members and invitations without manual database work?
- Are recurring maintenance tasks repeatable, auditable, and bounded?
- Are expensive routes protected from accidental or abusive overuse?
- Can support/debug workflows inspect operational state without exposing
  secrets, provider keys, credentials, prompts, or raw sensitive result values?

## Scope

Phase 11 includes:

- Workspace role management hardening.
- Invitation lifecycle cleanup and clearer state handling.
- Maintenance command/job foundation for repeatable operational tasks.
- Audit coverage for admin and maintenance actions.
- Rate limits or abuse guards around expensive LLM, embedding, evaluation, and
  visualization routes.
- Operational health/status surfaces for admins.
- Focused authorization and regression tests around owner/admin/member
  boundaries.

Phase 11 does not include full production deployment, containerization, backup
automation, external monitoring, or infrastructure runbooks. Those belong to
Phase 12.

## Admin Contract

Workspace administration must stay workspace-scoped and role-aware.

Initial role capabilities:

- `owner`
  - manage workspace members
  - change member roles
  - remove members
  - create, revoke, and inspect invitations
  - run or inspect workspace maintenance actions
- `admin`
  - manage workspace resources and invitations where already allowed
  - inspect operational status for the workspace
  - run safe maintenance actions when explicitly allowed
- `member`
  - use workspace resources
  - read only safe selector/status data
  - never manage members, roles, invitations, provider secrets, or maintenance
    controls

Admin responses must not expose provider keys, encrypted secrets, database
credentials, SMTP secrets, raw prompt payloads, or raw sensitive result rows.

## Maintenance Contract

Repeatable maintenance work should run through explicit commands or a small
job-runner abstraction. Each maintenance run should be idempotent where
practical and produce an audit trail.

Initial maintenance tasks:

- audit log retention pruning
- stale invitation cleanup
- query memory embedding backfill
- query memory health/recommendation recalculation
- local evaluation run execution/storage

Each task should capture:

- workspace scope when applicable
- actor or system identity
- started/completed timestamps
- status: `succeeded`, `failed`, or `skipped`
- bounded counts and summary metadata
- error code/message summary without secret values

## Backend Work

1. Add workspace member-management endpoints for role changes and member
   removal, if missing.
2. Add stale invitation cleanup as a repeatable command or maintenance service.
3. Add maintenance run records or structured audit events for operational
   tasks.
4. Add a bounded command/job pattern for audit retention, embedding backfill,
   memory health recalculation, and evaluation runs.
5. Add abuse guards for expensive routes:
   - chat ask pipeline
   - visualization planner
   - LLM judge
   - embedding/backfill
   - evaluation benchmark execution
6. Add operational status helpers for workspace admins.
7. Expand owner/admin/member authorization tests across admin routes.

## Frontend Work

1. Improve Workspace Settings for member administration:
   - member list
   - role display
   - role change controls for allowed actors
   - member removal controls for allowed actors
2. Improve invitation state display:
   - pending
   - accepted
   - revoked
   - expired
3. Add admin-only operational status surfaces where useful:
   - retention last run
   - stale invitation cleanup status
   - embedding backfill status
   - evaluation run status
4. Keep member-facing UI safe and minimal; members should not see admin-only
   controls or secret-bearing operational detail.

## Security And Safety Requirements

- Every admin/maintenance route must enforce workspace membership and role
  boundaries.
- Non-members must receive `403` or `404` according to existing route patterns,
  never `500`.
- Members must not be able to mutate roles, invitations, maintenance runs, or
  provider/database secrets.
- Expensive actions must have bounded inputs, safe timeouts, and rate/abuse
  guards.
- Maintenance commands must be idempotent enough to retry after interruption.
- Audit logs and operational summaries must stay secretless.

## Evaluation Strategy

Use several layers:

1. Unit tests
   - role transition rules
   - maintenance services
   - rate-limit/guard helpers

2. Route tests
   - owner/admin/member/non-member access
   - secretless response contracts
   - expected `403` behavior

3. Command tests
   - dry-run or isolated database execution for maintenance commands
   - idempotent retry behavior

4. Frontend tests
   - admin controls render only for allowed roles
   - member views hide restricted actions
   - operational status renders bounded summaries

5. Cross-database quality benchmarks
   - Use `docs/cross_database_quality_plan.md` as the follow-up benchmark
     contract.
   - Compare executed results rather than exact generated SQL strings.
   - Track correctness by database, model/provider, difficulty, memory
     strategy, and visualization outcome.
   - Keep benchmark storage and maintenance runs secretless and bounded.

## Acceptance Criteria

- Workspace owners can manage members and invitations without manual database
  intervention.
- Owner/admin/member permissions are covered by focused route tests.
- Maintenance tasks are repeatable, bounded, auditable, and safe to retry.
- Expensive LLM, embedding, visualization, and evaluation paths have abuse
  guards.
- Admin operational status is visible without exposing secrets or raw sensitive
  data.
- Frontend admin controls only appear for authorized roles.
- Backend and frontend smoke docs include the new admin/operations checks.
- The cross-database quality benchmark plan is ready to implement once the
  operational foundations are stable.

## Suggested Slices

1. Add this plan.
2. Add or harden workspace member role/removal endpoints and tests.
3. Add stale invitation cleanup service/command and tests.
4. Add maintenance run audit/status foundation.
5. Add bounded commands for retention, embedding backfill, memory health, and
   evaluation runs.
6. Add abuse guards around expensive routes.
7. Add Workspace Settings admin UI improvements.
8. Add operational status UI for admins.
9. Update backend/frontend smoke docs and run full verification.
10. Start cross-database benchmark fixtures from
    `docs/cross_database_quality_plan.md`.
