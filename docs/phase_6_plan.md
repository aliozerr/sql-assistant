# Phase 6 Plan

This document defines the Phase 6 scope after the Phase 5 embedding and
pgvector retrieval branch.

Phase 5 made approved-memory retrieval real and measurable: platform-managed
embedding providers, pgvector storage, database-side nearest-neighbor retrieval,
retrieval trace visibility, and a developer-facing evaluation fixture are now
in place. Phase 6 should add quality and feedback signals around generated SQL,
answers, and reusable memory without weakening the existing safety contract.

## Source Documents Reviewed

- `README.md`
- `docs/project_handoff.md`
- `docs/frontend_backlog.md`
- `docs/phase_4_plan.md`
- `docs/phase_4_rag_adr.md`
- `docs/phase_5_plan.md`
- `docs/backend_smoke_test.md`
- `docs/frontend_smoke_test.md`
- `docs/vanna_style_platform_plan.tex`
- Current backend/frontend state after Phase 5 retrieval work

The older Vanna plan names Phase 6 as the judge and feedback layer. The current
codebase already has deterministic `query_safety` metadata and manual memory
review, so Phase 6 should build on those foundations rather than replacing
them with a broad autonomous approval system.

## Current Post-Phase-5 State

Implemented:

- Working `/ask` SQL query loop with schema/routine context, approved-memory
  retrieval, bounded recent conversation context, read-only validation,
  bounded execution, answer synthesis, and assistant metadata.
- Query memory candidate capture for successful query runs.
- Manual candidate review UI and API for candidate/approved/rejected states.
- Platform-managed embedding provider support:
  - `fake`
  - `local_http`
  - `openai_compatible`
- Stale/missing/failed embedding refresh and backfill.
- PostgreSQL `pgvector` storage with JSON compatibility fallback.
- Approved-memory retrieval through pgvector with JSON/Python fallback.
- Retrieval backend and top-match visibility in SQL trace metadata/UI.
- Developer-facing retrieval evaluation fixture.
- Deterministic query-safety metadata for table/column/dialect checks.
- Audit log pruning helper and secretless audit metadata. Runtime audit
  retention enforcement still needs an explicit scheduled or maintenance path.

Still intentionally not implemented:

- LLM judge for question/SQL/result/answer alignment.
- Automatic candidate-to-approved promotion.
- Direct SQL reuse from memory.
- Negative memory or rejected-memory retrieval signals.
- Visualization/chart spec generation.
- MCP wrappers.

## Phase 6 Goal

Add trustworthy quality signals before any future automation.

Phase 6 should answer these questions:

1. Did deterministic pipeline signals indicate a safe, successful query run?
2. Did the result shape expose obvious issues such as missing columns or empty
   results?
3. Did answer synthesis complete without provider or parser failure?
4. Did the user say the answer was useful or wrong?
5. Should a candidate remain a candidate, be rejected, or become eligible for
   human approval?

The goal is not to auto-approve everything. The goal is to collect structured,
auditable signals that make later automation safer.

## Phase 6 Non-Goals

Do not include these in Phase 6 unless the team explicitly re-scopes the phase:

- Fully automatic approval as the default path.
- Direct SQL reuse or direct execution of stored memory SQL.
- Blocking every chat answer on an LLM judge.
- LLM-based answer judging in this phase. Keep this deferred until the
  deterministic quality and feedback loop has been observed in real use.
- Chart generation or deterministic visualization rendering.
- MCP server implementation.
- Broad frontend redesign.

These should remain later-phase work after judge and feedback quality are
measured.

## Quality Signal Strategy

Phase 6 should use layered checks:

1. Deterministic checks first.
   - Already existing SQL validation and query safety stay mandatory.
   - Extend result-shape checks where they are cheap and reliable.

2. Optional LLM judge later.
   - Phase 6 keeps the judge deterministic.
   - LLM judging remains a later phase/slice after the feedback loop is proven.
   - Any future judge must be metadata-only and non-blocking at first.

3. User feedback third.
   - Capture explicit user feedback such as useful/not useful.
   - Treat feedback as a signal for review, not instant approval.
   - Preserve workspace/session/user isolation.

4. Review workflow remains the final authority.
   - Manual approval stays the default safe boundary.
   - Automatic approval can be reconsidered only after enough judge and feedback
     evidence exists.

## Judge Metadata Model

Assistant message metadata should gain a deterministic `quality_judge` object
when signal-based quality checks have run. This object is not an LLM semantic
judge and should not be treated as proof that the SQL and answer are correct.

```json
{
  "status": "passed",
  "mode": "deterministic",
  "question_sql_alignment": "passed",
  "result_answer_alignment": "not_run",
  "memory_usage_alignment": "passed",
  "score": 0.86,
  "warnings": [],
  "error_code": null
}
```

Allowed statuses:

- `not_run`
- `passed`
- `warning`
- `failed`
- `error`

Allowed modes:

- `deterministic`
- `llm` (reserved for a later phase)
- `combined` (reserved for a later phase)

Do not store:

- provider API keys
- raw provider error bodies
- full result rows
- database credentials
- private user identifiers beyond existing scoped ids

## Feedback Model

Phase 6 should add explicit user feedback records instead of hiding feedback in
message metadata only.

Proposed entity: `ChatMessageFeedback`

Fields:

- `id`
- `workspace_id`
- `chat_session_id`
- `chat_message_id`
- `user_id`
- `rating`: `positive`, `negative`, `neutral`
- `reason`: optional short enum or free text
- `metadata_json`
- timestamps

Recommended initial feedback reasons:

- `correct`
- `incorrect_sql`
- `incorrect_answer`
- `wrong_data`
- `not_useful`
- `saved_for_review`

Feedback should be workspace-scoped, auditable, and updateable by the same user
or workspace admins depending on the product decision.

Implemented endpoint shape:

- `GET /workspaces/{workspace_id}/sessions/{chat_session_id}/messages/{message_id}/feedback`
- `PUT /workspaces/{workspace_id}/sessions/{chat_session_id}/messages/{message_id}/feedback`

## Memory Policy For Phase 6

Candidate and approved memory behavior should remain conservative:

- Candidate memories are still created only after successful safe execution.
- Approved memories are still manually approved.
- Negative feedback should not delete memory automatically.
- Negative feedback should mark candidates or approved memories for review.
- Rejected memories should remain excluded from positive prompt context.

Future automation can use:

- deterministic safety status
- judge score
- execution success
- user feedback
- repeated successful use
- schema hash stability
- no negative feedback

But Phase 6 should only prepare these signals. It should not make automatic
approval the default behavior.

## Phase 6 Implementation Steps

### Step 1: Phase 6 Baseline And Docs

Purpose:

- Align the team on the judge/feedback scope.
- Confirm Phase 5 retrieval is clean before quality automation begins.

Work:

- Add this plan.
- Re-run Phase 5 verification.
- Confirm approved memories still enter SQL generation only as examples.
- Confirm retrieval metadata is visible and secretless.

Verification:

```bash
uv run pytest
uv run ruff check src tests
uv run mypy src tests
npm --prefix frontend test
npm --prefix frontend run build
uv run alembic upgrade head
uv run sql-assistant-evaluate-memory --top-k 5
```

### Step 2: Deterministic Result-Shape Checks

Purpose:

- Add cheap non-LLM quality checks before introducing judge calls.

Backend:

- Extend `query_safety` or add a small `quality_judge` service for deterministic
  checks.
- Check whether generated SQL referenced known tables/columns.
- Check whether execution returned columns.
- Check empty result behavior.
- Record warnings without blocking successful answers.

Tests:

- Missing result columns produce a warning.
- Empty result is recorded as a warning, not a failure.
- Existing valid query pipeline behavior remains unchanged.
- Metadata remains secretless.

Out of scope:

- LLM judge.
- Automatic approval.

### Step 3: User Feedback API

Purpose:

- Capture explicit user feedback on assistant messages.

Backend:

- Add feedback model and migration.
- Add schemas for create/update/list feedback.
- Add endpoints:
  - `PUT /workspaces/{workspace_id}/sessions/{chat_session_id}/messages/{message_id}/feedback`
  - `GET /workspaces/{workspace_id}/sessions/{chat_session_id}/messages/{message_id}/feedback`
- Enforce workspace/session/message/user access.
- Add audit events for feedback creation/update.

Tests:

- Users can feedback their workspace messages.
- Cross-workspace access is rejected.
- Feedback metadata does not expose secrets.
- Updating feedback is idempotent or clearly constrained.

Out of scope:

- UI polish beyond a minimal control.
- Automatic memory approval based on feedback.

### Step 4: Frontend Feedback Controls

Purpose:

- Let users mark answers as useful or not useful.

Frontend:

- Add compact feedback controls on assistant messages.
- Use icons/buttons with clear states.
- Show pending/saved/error states.
- Avoid crowding the chat message body.

Tests:

- API client tests for feedback endpoints.
- Component/UI tests if existing test structure supports it.
- Build and frontend tests.

Out of scope:

- Full feedback analytics dashboard.

### Step 5: Feedback-Aware Memory Review

Purpose:

- Surface feedback signals where memory review decisions happen.

Backend:

- Add feedback summary fields to query memory candidate responses:
  - positive count
  - negative count
  - neutral count
  - latest feedback rating
  - latest feedback reason
- Keep raw feedback text limited and scoped.

Frontend:

- Show compact feedback summary in the Memory review panel.
- Highlight candidates with negative feedback as review-risk.

Tests:

- Candidate responses include scoped feedback summaries.
- Memory review UI renders summaries without raw JSON blobs.

Out of scope:

- Automatic status transitions.

### Step 6: Optional LLM Judge Contract

Purpose:

- Document the future provider-backed judge path without implementing it in
  Phase 6.

Backend:

- Deferred for a later phase after deterministic quality and user feedback are
  observed.
- Future work can add `answer_judge.md` or `quality_judge.md` after deciding
  whether the selected LLM provider or a deployment-level judge provider should
  be used.
- Judge inputs:
  - user question
  - generated SQL
  - schema summary
  - execution columns
  - small result sample or aggregate summary
  - final answer
  - memory examples used
- Judge output:
  - score
  - status
  - warnings
  - short explanation
- Store secretless `quality_judge` metadata.

Tests:

- Not applicable in Phase 6.
- Future judge tests must cover response parsing, non-blocking failures, and
  prompt/result-row bounds.

Out of scope:

- Blocking chat on judge result.
- Auto-approval from judge score alone.

### Step 7: Candidate Review Rules Foundation

Purpose:

- Prepare later automation while keeping manual approval.

Backend:

- Add a service that computes a candidate review recommendation:
  - `approve_candidate`
  - `needs_review`
  - `reject_candidate`
- Inputs:
  - validation status
  - execution status
  - query safety status
  - quality judge status/score
  - feedback summary
  - schema hash match
  - retrieval confidence
- Store recommendation in candidate review metadata.

Frontend:

- Show recommendation as a non-authoritative label in Memory review.

Tests:

- Negative feedback prevents approve recommendation.
- Low judge score produces needs-review or reject recommendation.
- Recommendation never changes status automatically.

Out of scope:

- Automatic approval.

### Step 8: Phase 6 Docs And Smoke Refresh

Purpose:

- Keep operational docs aligned with feedback and judge behavior.

Docs:

- Update README with feedback and judge metadata.
- Update backend smoke with feedback API checks.
- Update frontend smoke with feedback controls.
- Update Phase 6 completion notes.

Verification:

```bash
uv run pytest
uv run ruff check src tests
uv run mypy src tests
npm --prefix frontend test
npm --prefix frontend run build
uv run alembic upgrade head
```

## Recommended Phase 6 Order

1. Add and review this Phase 6 plan.
2. Add deterministic result-shape quality checks.
3. Add user feedback model, API, and audit events.
4. Add compact frontend feedback controls.
5. Add feedback summaries to memory review.
6. Defer optional LLM judge contract until the user provides the desired judge
   prompt and evaluation policy.
7. Add candidate review recommendation service.
8. Refresh smoke docs and README.

## Recommended PR / Commit Slices

Keep Phase 6 in small reviewable commits:

1. `Document Phase 6 judge and feedback plan`
   - Scope, non-goals, and implementation order.

2. `Add deterministic quality checks`
   - Result-shape warnings.
   - Secretless `quality_judge` metadata foundation.

3. `Add chat message feedback model`
   - Migration.
   - Service and schemas.
   - Route tests.

4. `Add feedback controls to chat`
   - API client functions.
   - Assistant-message feedback UI.
   - Frontend tests/build.

5. `Show feedback signals in memory review`
   - Candidate response summaries.
   - Memory review panel labels.

6. `Defer optional answer judge contract`
   - Keep LLM judge as a later phase decision.
   - Preserve deterministic `quality_judge` metadata as the Phase 6 signal.

7. `Add memory review recommendations`
   - Recommendation service.
   - Review metadata.
   - Tests.

8. `Refresh Phase 6 docs and smoke checks`
   - README.
   - Backend smoke.
   - Frontend smoke.

## Phase 6 Acceptance Criteria

Phase 6 can be considered complete when:

- The system records deterministic quality metadata for query answers.
- Users can mark assistant answers as useful or not useful.
- Feedback is workspace/session/message scoped.
- Feedback creates secretless audit events.
- Memory review can show feedback summaries.
- Memory review can show feedback-aware, non-authoritative recommendations.
- LLM judge is explicitly deferred and not required for Phase 6 completion.
- Candidate review recommendations exist but do not auto-change status.
- Manual approval remains the only approval path.
- Approved memories remain examples only; generated SQL still goes through
  validation and bounded execution.
- Backend and frontend verification passes.

## Phase 6 Completion Notes

Implemented in this branch:

- Deterministic `quality_judge` metadata for generated SQL/result/answer
  pipeline runs.
- Signal-based quality scoring rather than a fixed score per overall status.
- Chat message feedback records with scoped GET/PUT API, audit events, and
  compact frontend controls.
- Memory review feedback summaries.
- Feedback-aware memory review recommendations that remain advisory only.
- SQL trace generated-SQL display, warning details, and no duplicate result
  preview inside trace.

Deferred beyond Phase 6:

- LLM-based answer judge.
- Any automatic candidate approval based on quality/recommendation/feedback.
- Direct SQL reuse from approved memory.

## Risks And Decisions

- **Automation pressure:** Do not turn judge or feedback into automatic approval
  too early. Use Phase 6 to collect evidence first.
- **Judge cost and latency:** LLM judge remains deferred. When added later, it
  should be optional and non-blocking at first. If it slows chat too much, move
  it behind a background workflow.
- **False confidence:** A judge score is not proof. Store warnings and scores,
  but keep manual review as the authority.
- **Feedback abuse:** Negative feedback should flag review risk, not
  immediately delete or reject memory.
- **Privacy:** Do not store full result rows or raw provider error bodies in
  judge/feedback metadata.
- **UI clutter:** Feedback controls should be compact. Chat should remain a
  working assistant, not a form-heavy review tool.

## Deferred Beyond Phase 6

- Automatic memory approval.
- Direct SQL reuse/adaptation for very high-similarity examples.
- Production quality analytics dashboard.
- Chart spec generation and deterministic chart rendering.
- MCP server wrapper over stable backend capabilities.
- Admin-level judge/feedback analytics.
