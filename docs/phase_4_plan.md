# Phase 4 Plan

This document defines the recommended Phase 4 scope after the Phase 3 query
loop work. It also records the Phase 3 carryover items that should either be
closed before Phase 4 starts or intentionally moved into Phase 4.

## Source Documents Reviewed

- `docs/phase_3_preparation.md`
- `docs/project_handoff.md`
- Current backend/frontend state from the Phase 3 branch

`docs/project_handoff.md` is older than the current branch state. It still
describes the chat page as a shell and lists Phase 3 as future work. Treat this
Phase 4 plan as the newer working plan until the handoff is refreshed.

## Current Phase 3 State

Implemented:

- Persistent chat messages.
- Chat message list/create routes.
- Frontend chat message flow.
- `/ask` query request contract.
- LLM SQL generation prompt flow.
- SQL generation JSON parsing.
- Read-only SQL validation.
- Bounded read-only execution.
- Answer synthesis.
- Audit metadata for chat query runs.
- Query memory candidate foundation.
- Database schema snapshot/cache foundation.
- Connection edit/update polish.
- Audit log newest-first ordering.
- Login redirect to Overview.

Phase 3 can be considered a working core MVP query loop, but several items
remain as stabilization or Phase 4 carryover.

## Phase 3 Carryover Items

### 1. Pipeline Status UX

Current state:

- Pipeline status is stored in assistant message metadata.
- The frontend renders pipeline badges for schema source, validation,
  execution, and answer synthesis status.
- Pipeline failure metadata is surfaced without exposing secrets.

Needed:

- Keep the pipeline metadata shape stable while Phase 4 retrieval work is
  added.

### 2. Structured Result UI

Current state:

- Result rows are stored in assistant message metadata.
- The chat UI renders a structured SQL trace with generated SQL, SQL hash,
  confidence, validation errors, result preview, row count, row limit,
  duration, and copy SQL action.

Needed:

- Keep the trace UI as the debugging surface for Phase 4.
- Consider a richer standalone result panel when chart work starts.

### 3. Memory Review Surface

Current state:

- Successful query runs create `query_memory_candidates`.
- Status values exist: `candidate`, `approved`, `rejected`.
- Backend review API exists for listing and approving/rejecting candidates.
- Frontend Memory section exists for filtering, inspecting, approving, and
  rejecting candidates.

Needed:

- Ensure only approved memories are eligible for retrieval later.
- Add retrieval and prompt-injection logic in Phase 4.

### 4. Routines Snapshot/Cache

Current state:

- Schema snapshot/cache exists.
- Routines are still discovered live.

Needed:

- Decide whether stored routines are important enough for Phase 4.
- If yes, add routine snapshot/cache similar to schema snapshots.
- Include routine snapshot hash in pipeline metadata.

### 5. Conversational Context

Current state:

- Each question is handled mostly as a standalone query.
- Prior chat messages are persisted but not intentionally used in SQL
  generation.

Needed:

- Include a bounded conversation summary or recent message window.
- Include previous SQL/result summary for follow-up questions.
- Handle questions like "break that down by country" or "show only the top 10".

### 6. Smoke Test Documentation

Current state:

- Backend and frontend smoke docs cover chat ask, structured result metadata,
  connection editing, and memory review workflows.

Needed:

- Keep smoke docs updated as Phase 4 adds approved memory retrieval and
  conversational context.

## Phase 4 Goal

Move from a working SQL chat MVP to a transparent, reviewable, and gradually
improving SQL assistant.

Phase 4 should prioritize visibility and review before automatic memory reuse.
Users should be able to inspect what SQL was generated, why a query failed, and
which memories are safe to approve before retrieval is introduced.

## Recommended Phase 4 Slices

### Slice 1: Pipeline Status And Result Transparency

Purpose:

- Make the existing pipeline understandable to users.
- Reduce debugging friction before adding RAG.
- Status: completed during Phase 3 stabilization.

Backend:

- Confirm assistant message metadata shape is stable enough for frontend use.
- Add small helper fields only if current metadata is awkward for UI.
- Keep secrets and raw credentials out of metadata.

Frontend:

- Render pipeline status badges.
- Render schema source badge.
- Render generated SQL in a collapsible or copyable panel.
- Render validation status and errors.
- Render execution status, row count, row limit, and duration.
- Render structured result table from metadata rows when available.

Tests:

- API metadata shape tests only if backend changes.
- Frontend API/type tests if metadata helpers are added.
- Build and frontend unit tests.

Out of scope:

- Charts.
- RAG.
- Memory approval UI.

### Slice 2: Query Memory Review API

Purpose:

- Turn candidate memories into a reviewable workflow.
- Status: completed during Phase 3 stabilization.

Backend:

- Add response schemas for query memory candidates.
- Add endpoints:
  - `GET /workspaces/{workspace_id}/query-memory/candidates`
  - `PATCH /workspaces/{workspace_id}/query-memory/candidates/{candidate_id}`
- Support filtering by database connection and status.
- Allow status transitions to `approved` or `rejected`.
- Store review metadata such as reviewer id and reviewed timestamp.
- Enforce workspace admin access for review actions.

Tests:

- Candidate listing.
- Workspace isolation.
- Admin/member access behavior.
- Status update behavior.
- Secretless response shape.

Out of scope:

- Embeddings.
- Retrieval.
- Prompt injection of memory examples.

### Slice 3: Query Memory Review UI

Purpose:

- Give the user/admin a practical place to approve or reject memories.
- Status: completed during Phase 3 stabilization.

Frontend:

- Add a memory review section or a panel under Chat/Metadata.
- Show candidate cards or a dense table with:
  - question
  - generated SQL
  - answer
  - confidence
  - schema hash
  - status
  - created time
- Add approve/reject actions.
- Add filters for database connection and status.

Tests:

- API client request shape.
- Build and frontend unit tests.

Out of scope:

- Vector similarity.
- Automatic memory reuse.

### Slice 4: RAG Design Decision

Purpose:

- Make retrieval architecture explicit before adding dependencies.

Decisions:

- Embedding provider:
  - Use OpenAI-compatible embedding API through a new provider abstraction?
  - Reuse existing LLM provider credentials when possible?
  - Add a separate embedding provider connection?
- Vector store:
  - Use Postgres `pgvector` in the platform database?
  - Keep a fallback path when pgvector is unavailable?
- Memory eligibility:
  - Only `approved` memories should be retrievable.
  - `candidate` memories should remain review-only.
- Retrieval thresholds:
  - Minimum similarity threshold.
  - Top-k limit.
  - Same database connection only vs same workspace.
- Prompt placement:
  - Add examples to SQL generation prompt as explicit approved memories.
  - Include SQL, question, and short explanation, not full result rows.

Deliverable:

- A short design note or ADR before implementation.

### Slice 5: Approved Memory Embeddings

Purpose:

- Prepare approved memories for retrieval.

Backend:

- Add embedding storage fields/table.
- Add pgvector migration if selected.
- Generate embeddings when a candidate is approved.
- Recompute embeddings when question/SQL content changes, if edits are added
  later.
- Store embedding provider metadata.

Tests:

- Embedding generation service with fake provider.
- Approval triggers embedding creation.
- Failure handling when embedding provider is unavailable.

Out of scope:

- Automatic prompt retrieval in production query flow until retrieval quality is
  tested.

### Slice 6: Memory Retrieval In SQL Generation

Purpose:

- Use approved memory to improve SQL generation.

Backend:

- On `/ask`, retrieve top-k approved memories for the selected database
  connection.
- Apply threshold logic.
- Add retrieved memory examples into `memory_context`.
- Record retrieval metadata:
  - matched memory ids
  - scores
  - threshold
  - whether memory was used
- Keep live generation fallback when no good memory exists.

Tests:

- No approved memory results in `memory_context = none`.
- Approved memory above threshold is included.
- Candidate/rejected memory is excluded.
- Workspace/database isolation is enforced.

### Slice 7: Conversational Follow-Up Support

Purpose:

- Make multi-turn chat more reliable.

Backend:

- Add a bounded recent-message context builder.
- Include previous user/assistant messages and previous SQL/result summary.
- Avoid sending large result rows into prompts.
- Track context usage metadata.

Tests:

- Context builder keeps bounded message count.
- Result rows are summarized, not dumped.
- Follow-up context is omitted when no history exists.

### Slice 8: Judge And Safety Layer

Purpose:

- Add a second-pass quality and safety check after SQL generation and before
  memory approval/reuse.

Backend:

- Add a lightweight judge prompt or deterministic checks.
- Evaluate:
  - Does SQL answer the question?
  - Is memory reuse appropriate?
  - Is the query still read-only?
  - Are requested columns/tables present in schema?
- Store judge metadata.

Out of scope:

- Blocking all answers automatically until judge behavior is proven.

## Recommended Phase 4 Order

1. Pipeline status and structured result UI.
2. Query memory review API.
3. Query memory review UI.
4. RAG design decision.
5. Approved memory embeddings.
6. Memory retrieval in SQL generation.
7. Conversational follow-up support.
8. Judge and safety layer.

## What Should Not Be Done First

- Do not add vector retrieval before memory approval exists.
- Do not send candidate memories into prompts automatically.
- Do not add chart generation before result UI and SQL trace are clear.
- Do not add broad refactors while the pipeline metadata contract is still
  stabilizing.
- Do not expose raw provider or database credentials in metadata, logs, or UI.

## Suggested Phase 4 First PR

Start with Slice 1 only:

- Render pipeline status badges.
- Render generated SQL.
- Render validation and execution metadata.
- Render structured result table from assistant message metadata.

This creates the debugging surface needed before memory/RAG changes.

## Verification Commands

Backend-focused changes:

```bash
uv run pytest tests/test_chat_message_routes.py tests/test_query_pipeline_service.py
uv run ruff check src tests
uv run mypy src tests
```

Frontend-focused changes:

```bash
npm --prefix frontend test
npm --prefix frontend run build
```

Migration changes:

```bash
uv run alembic upgrade head
uv run alembic current
```
