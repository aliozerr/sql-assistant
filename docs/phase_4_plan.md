# Phase 4 Plan

This document defines the Phase 4 scope after the Phase 3 query loop merge.
Phase 3 shipped the working SQL chat MVP; Phase 4 should make that MVP more
stable, more reusable, and ready for safe approved-memory retrieval.

## Source Documents Reviewed

- `README.md`
- `docs/project_handoff.md`
- `docs/phase_3_preparation.md`
- `docs/backend_smoke_test.md`
- `docs/frontend_smoke_test.md`
- `docs/frontend_backlog.md`
- `docs/vanna_style_platform_plan.tex`
- Current backend/frontend state on `feature/schema-memory-foundation`

`docs/project_handoff.md`, `README.md`, and `docs/frontend_backlog.md` still
contain some pre-Phase-3 wording. Treat this file as the current working plan
for Phase 4 until those broader docs are refreshed.

## Current Post-Phase-3 State

Implemented:

- Persistent chat messages.
- Chat message list/create/clear routes.
- Frontend chat message flow with Enter-to-send and Shift+Enter multiline.
- `/ask` query request contract.
- LLM SQL generation prompt flow.
- SQL generation JSON parsing.
- Read-only SQL validation.
- Bounded read-only execution.
- Answer synthesis.
- Structured query trace metadata in assistant messages.
- Frontend pipeline badges, SQL trace, and result table rendering.
- Query memory candidate creation for successful query runs.
- Query memory review API.
- Frontend Memory review UI for candidate/approved/rejected records.
- Database schema snapshot/cache foundation.
- Schema snapshot invalidation when a database connection is updated.
- Connection edit/update polish.
- Audit log newest-first ordering.
- Audit log retention configuration.
- Login redirect to Overview.

Still intentionally not implemented:

- Approved memory retrieval during SQL generation.
- Embeddings and vector similarity search.
- Automatic memory approval.
- Conversational follow-up context.
- Routine snapshot/cache.
- Judge/safety scoring beyond deterministic read-only SQL validation.
- Chart/visualization generation.
- MCP wrappers around stable backend capabilities.

## Phase 4 Goal

Move from a working SQL chat MVP to a schema-aware and memory-ready assistant.

Phase 4 should avoid jumping directly into fully automatic RAG. The safer path
is:

1. Make database metadata snapshots more complete and durable.
2. Prepare approved memories for retrieval.
3. Add retrieval in a transparent way with metadata and fallback behavior.
4. Add bounded conversational context after retrieval behavior is testable.

The user-facing principle is visibility first. Users should be able to see when
schema snapshots, approved memory, or conversation context affected an answer.

## Phase 4 Implementation Steps

### Step 1: Refresh Planning And Docs

Purpose:

- Align Phase 4 with the actual Phase 3 merge state.
- Avoid repeating work already completed during Phase 3 stabilization.

Work:

- Update this plan with current implemented/carryover state.
- Make clear that memory review is already available.
- Make clear that retrieval, embeddings, and follow-up context are Phase 4 work.

Verification:

- Documentation review only.

### Step 2: Routine Snapshot Foundation

Purpose:

- Stop discovering routines live on every query when routine metadata is needed.
- Bring routines closer to the existing schema snapshot behavior.

Backend:

- Add a `DatabaseRoutineSnapshot` model or extend the snapshot approach with a
  separate stored routine payload.
- Store workspace id, database connection id, routine JSON, routine hash,
  routine count, and timestamps.
- Add service functions:
  - create routine snapshot
  - get latest routine snapshot
  - delete routine snapshots for a connection
  - serialize/deserialize routine metadata
- Update routine discovery endpoint to persist a snapshot.
- Invalidate routine snapshots when a database connection is updated or deleted.

Pipeline:

- Prefer latest routine snapshot in `/ask`.
- Fall back to live routine discovery when no snapshot exists.
- Record `routine_source`, `routine_hash`, and `routine_discovery_status` in
  assistant message metadata.

Tests:

- Model/service tests for snapshot create/get/delete.
- Route tests for routine discovery persistence and invalidation.
- Pipeline tests proving snapshot-first behavior.

Out of scope:

- Routine embeddings.
- Routine-level semantic retrieval.

### Step 3: Metadata Snapshot UX And Smoke Coverage

Purpose:

- Make metadata freshness visible before using snapshots for retrieval.

Frontend:

- Show schema snapshot source/hash where useful.
- Show routine snapshot source/hash when available.
- Keep the existing metadata discovery flow, but make cached state less
  surprising after logout/reload.

Docs:

- Update backend/frontend smoke docs for schema and routine snapshot behavior.

Tests:

- Frontend API/type tests only if response contracts change.
- Build and frontend tests.

Out of scope:

- Full metadata admin dashboard.

### Step 4: Approved Memory Retrieval Design

Purpose:

- Make the RAG architecture explicit before adding dependencies.

Decisions:

- Embedding provider:
  - Reuse existing LLM provider credentials for OpenAI-compatible embeddings, or
    create a separate embedding-provider connection.
  - Decide the default local/dev fallback when embeddings are not configured.
- Vector store:
  - Prefer platform PostgreSQL with `pgvector`.
  - Keep behavior graceful when pgvector is unavailable.
- Eligibility:
  - Only `approved` memories can be retrieved.
  - `candidate` memories remain review-only.
  - `rejected` memories are never used as positive examples.
- Isolation:
  - Retrieval should be scoped to workspace and database connection.
  - Schema hash should be recorded and used as a strong filter or warning.
- Thresholds:
  - Define top-k.
  - Define minimum similarity threshold.
  - Define high-confidence vs low-confidence prompt behavior.
- Prompt placement:
  - Add approved examples to the SQL generation prompt as `memory_context`.
  - Include question, SQL, confidence/review metadata, and short explanation.
  - Do not include large result rows.

Deliverable:

- `docs/phase_4_rag_adr.md` defines the accepted Phase 4 retrieval design.

### Step 5: Embedding Storage For Approved Memories

Purpose:

- Prepare approved query memories for similarity search.

Backend:

- Add an embedding storage model/table or fields tied to query memory
  candidates.
- Add migration for pgvector or a chosen storage fallback.
- Add embedding service abstraction with a fake provider for tests.
- Generate embeddings when a candidate is approved.
- Store embedding model/provider metadata.
- Record embedding status and error metadata without exposing secrets.

Tests:

- Embedding service unit tests with fake provider.
- Approval creates or updates embedding records.
- Failed embedding generation does not break the review transition.
- Workspace/database isolation remains intact.

Out of scope:

- Automatic prompt retrieval.
- Automatic memory approval.

### Step 6: Approved Memory Retrieval In SQL Generation

Purpose:

- Use reviewed, approved examples to improve SQL generation.

Backend:

- On `/ask`, retrieve top-k approved memories for the selected workspace and
  database connection.
- Apply threshold logic.
- Exclude candidate and rejected records.
- Add retrieved examples into `memory_context`.
- Record retrieval metadata:
  - matched memory ids
  - similarity scores
  - threshold
  - top-k
  - whether memory context was used
  - fallback reason when no memory was used
- Keep schema-first SQL generation when no memory qualifies.

Tests:

- No approved memory results in `memory_context = none`.
- Approved memory above threshold is included.
- Candidate/rejected memory is excluded.
- Workspace/database isolation is enforced.
- Retrieval metadata is persisted in assistant message metadata.

Out of scope:

- Direct SQL reuse without generation.
- User-visible memory auto-approval.

### Step 7: Conversational Follow-Up Context

Purpose:

- Make follow-up questions more reliable.

Backend:

- Add a bounded recent-message context builder.
- Include recent user questions, assistant answers, and previous SQL summaries.
- Summarize result metadata instead of dumping rows.
- Add context usage metadata to assistant messages.

Tests:

- Context builder keeps bounded message count.
- Result rows are summarized, not copied in full.
- Follow-up context is omitted when no useful history exists.
- SQL generation prompt includes the expected context.

Out of scope:

- Long-term semantic conversation memory.

### Step 8: Judge And Safety Layer

Purpose:

- Add a second-pass quality signal before future automatic memory approval or
  direct memory reuse.

Backend:

- Add deterministic checks first where possible:
  - read-only validation still passes
  - referenced tables/columns exist in schema context
  - selected database provider matches dialect
- Add an optional LLM judge later for:
  - question/SQL alignment
  - result/answer alignment
  - memory reuse appropriateness
- Store judge metadata in assistant message metadata and candidate memory
  metadata.

Out of scope:

- Blocking every answer on judge output until behavior is proven.
- Automatic approval based only on judge output.

## Recommended Phase 4 Order

For the current branch, start here:

1. Refresh Phase 4 planning docs. Completed.
2. Add routine snapshot foundation. Completed.
3. Add metadata snapshot UX/smoke coverage. Completed.
4. Write the approved-memory retrieval ADR. Completed in
   `docs/phase_4_rag_adr.md`.
5. Add embedding storage for approved memories. Completed.
6. Add approved memory retrieval into SQL generation. Completed.
7. Add bounded conversational follow-up context. Completed.
8. Add judge/safety metadata. Completed with deterministic metadata first.

## Phase 4 Completion Notes

Phase 4 now provides the schema-memory foundation:

- schema and routine snapshots with hashes
- approved query-memory embedding storage
- approved memory retrieval scoped to workspace and database connection
- bounded recent-conversation context for follow-up questions
- deterministic query safety metadata
- frontend SQL trace visibility for memory, history, and safety summaries

The following items are intentionally deferred:

- real OpenAI-compatible embedding provider integration
- pgvector-backed nearest-neighbor retrieval and vector indexes
- automatic memory approval
- direct SQL reuse from memory
- LLM judge gating
- chart or visualization generation

## RAG And Memory Policy

- Manual approval remains the only approval path for now.
- Automatic approval should be reconsidered after retrieval and judge metadata
  are stable.
- Candidate memories must not be injected into SQL generation prompts.
- Approved memories are examples, not commands. Generated SQL still goes through
  validation and bounded execution.
- Retrieval must be transparent in metadata and UI.
- Retrieval must always have a cold-start fallback.

## What Should Not Be Done First

- Do not add vector retrieval before the embedding and threshold design is
  explicit.
- Do not send candidate memories into prompts automatically.
- Do not add direct SQL reuse before retrieval quality is measured.
- Do not add chart generation before memory/retrieval metadata is stable.
- Do not add broad refactors while pipeline metadata is still evolving.
- Do not expose raw provider or database credentials in metadata, logs, or UI.

## Verification Commands

Backend-focused changes:

```bash
uv run pytest tests/test_database_connection_routes.py tests/test_query_pipeline_service.py tests/test_query_memory_service.py tests/test_query_memory_routes.py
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

Before a Phase 4 PR:

```bash
uv run pytest
npm --prefix frontend test
npm --prefix frontend run build
```
