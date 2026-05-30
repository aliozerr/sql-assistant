# Phase 5 Plan

This document defines the Phase 5 scope after the Phase 4 schema-memory
foundation branch.

Phase 4 made the SQL assistant schema-aware, memory-aware, and observable:
schema/routine snapshots, approved-memory retrieval metadata, bounded
conversation context, deterministic query-safety metadata, and frontend trace
visibility are now in place. Phase 5 should harden the retrieval layer so it can
use real embeddings and database-side vector search without changing the core
safety contract.

## Source Documents Reviewed

- `README.md`
- `docs/phase_4_plan.md`
- `docs/phase_4_rag_adr.md`
- `docs/backend_smoke_test.md`
- `docs/frontend_smoke_test.md`
- `docs/vanna_style_platform_plan.tex`
- Current backend/frontend state on `feature/schema-memory-foundation`

The older Vanna plan lists query memory and similarity search as Phase 5. The
current codebase already completed the first safe slice of that work in Phase 4:
manual memory review, embedding records, JSON-backed similarity, approved
memory prompt injection, and trace metadata. Treat this Phase 5 plan as the
updated implementation plan for the next branch.

## Current Post-Phase-4 State

Implemented:

- Working `/ask` query loop with SQL generation, validation, bounded execution,
  answer synthesis, and assistant message metadata.
- Schema and routine snapshots with hashes and snapshot-first pipeline usage.
- Query memory candidates for successful query runs.
- Manual memory review API and frontend Memory review UI.
- Embedding storage records for approved memories.
- Fake deterministic embedding provider for tests.
- JSON-backed embedding storage and Python-side similarity scoring.
- Approved-memory retrieval scoped to workspace and database connection.
- Similarity thresholds:
  - `query_memory_top_k = 5`
  - `query_memory_min_similarity = 0.70`
  - `query_memory_strong_similarity = 0.90`
- Bounded recent conversation context for follow-up questions.
- Deterministic `query_safety` metadata.
- Frontend SQL trace details for memory, history, and safety summaries.

Still intentionally not implemented:

- Real OpenAI-compatible embedding provider calls.
- Workspace-level embedding provider connection UI.
- Background/backfill workflow for embeddings.
- PostgreSQL `pgvector` storage and nearest-neighbor indexes.
- Retrieval evaluation metrics and calibration workflow.
- Automatic memory approval.
- Direct SQL reuse from memory.
- LLM judge gating.
- Chart/visualization generation.

## Phase 5 Goal

Move from a functional retrieval prototype to a production-ready approved-memory
retrieval foundation.

The goal is not to make the assistant fully autonomous. Phase 5 should make
retrieval real, measurable, and operationally safe:

1. Add real embedding provider support while keeping the fake provider for
   tests.
2. Add embedding retry/backfill for approved memories.
3. Move retrieval from JSON/Python similarity to PostgreSQL `pgvector`.
4. Add retrieval observability and calibration data.
5. Keep manual approval, fresh SQL generation, validation, and bounded execution
   as mandatory safeguards.

## Phase 5 Non-Goals

Do not include these in Phase 5 unless the team explicitly re-scopes the phase:

- Automatic candidate-to-approved promotion.
- Direct execution or direct reuse of stored SQL.
- LLM judge as a blocking gate.
- User feedback learning loop.
- Chart generation or chart spec rendering.
- MCP server wrapper work.
- Broad frontend redesign.

These should remain later-phase work after retrieval quality is measured.

## Phase 5 Implementation Steps

### Step 1: Phase 5 Baseline And Docs

Purpose:

- Align the team on what Phase 5 does and does not include.
- Confirm Phase 4 is clean before adding provider/vector dependencies.

Work:

- Add this plan.
- Re-run the Phase 4 verification set.
- Record the current known deferred decisions:
  - config-based embedding provider first
  - no automatic approval
  - no direct SQL reuse
  - pgvector inside the platform PostgreSQL database

Verification:

```bash
uv run pytest
uv run ruff check src tests
uv run mypy src tests
npm --prefix frontend test
npm --prefix frontend run build
uv run alembic upgrade head
```

### Step 2: Real Embedding Provider Integration

Purpose:

- Replace the fake-only embedding path with a real provider path for approved
  memory embeddings.

Backend:

- Extend `embedding_service.py` with an OpenAI-compatible embedding adapter.
- Use existing `Settings` fields:
  - `EMBEDDING_PROVIDER_TYPE`
  - `EMBEDDING_API_KEY`
  - `EMBEDDING_BASE_URL`
  - `EMBEDDING_MODEL`
  - `EMBEDDING_DIMENSIONS`
- Keep `fake` provider for tests and local deterministic behavior.
- Add timeout/error handling.
- Store provider/model/dimensions in `query_memory_embeddings`.
- Never store API keys or raw provider errors in metadata.

Tests:

- Fake provider remains deterministic.
- OpenAI-compatible request payload is formed correctly with mocked HTTP.
- Provider errors mark embedding status as `failed`.
- Missing config remains non-blocking.

Out of scope:

- Frontend UI for embedding provider connections.
- Per-workspace embedding provider selection.

### Step 3: Embedding Backfill And Retry Workflow

Purpose:

- Make approved memories recover from missing or failed embeddings after config
  is added or provider outages resolve.

Backend:

- Add service functions to list approved memories with:
  - no embedding record
  - `failed` embedding
  - stale provider/model/dimensions metadata
- Add an idempotent backfill function that generates embeddings in batches.
- Record result counts:
  - attempted
  - embedded
  - failed
  - skipped
- Keep failures non-blocking and secretless.

Developer UX:

- Prefer a backend service plus a small CLI/command entrypoint if the project
  already has a command pattern available.
- If no command pattern exists, start with service-level tests and document the
  manual invocation path before adding extra framework.

Tests:

- Backfill embeds approved records without embeddings.
- Backfill retries failed records.
- Backfill skips candidate/rejected memories.
- Backfill preserves workspace/database isolation.

Out of scope:

- Scheduled background worker infrastructure.

### Step 4: pgvector Storage Migration

Purpose:

- Move from JSON fallback storage toward database-side vector retrieval.

Backend:

- Enable `CREATE EXTENSION IF NOT EXISTS vector`.
- Add a vector column or vector-specific table field for query memory
  embeddings.
- Keep `embedding_json` temporarily as a compatibility/fallback field unless the
  migration can safely backfill all existing records.
- Add indexes after the expected query path is clear:
  - workspace id
  - database connection id
  - candidate id
  - vector index when data volume justifies it
- Record a fallback reason if pgvector is unavailable in a runtime environment.

Tests:

- Alembic upgrade/downgrade works on the project PostgreSQL image.
- Existing approved memory embedding rows survive migration.
- Retrieval can skip vector search gracefully if vector storage is unavailable.

Out of scope:

- Separate vector database such as Qdrant or Weaviate.

### Step 5: pgvector Retrieval Service

Purpose:

- Use database-side nearest-neighbor search for approved memory retrieval.

Backend:

- Replace or supplement Python-side similarity with a pgvector query.
- Keep eligibility unchanged:
  - approved candidate
  - embedded status
  - same workspace
  - same database connection
- Preserve application-level 0.0-1.0 similarity normalization.
- Preserve `top_k`, `min_similarity`, and `strong_similarity` semantics.
- Keep fallback behavior:
  - `not_configured`
  - `no_embedding`
  - `no_match`
  - `failed`
- Keep JSON/Python retrieval as a test fallback if helpful.

Tests:

- Top-k ordering is correct.
- Threshold filtering is correct.
- Candidate/rejected records are excluded.
- Workspace/database isolation is enforced.
- Fallback metadata is recorded when vector retrieval cannot run.

Out of scope:

- Direct SQL reuse from high-similarity matches.

### Step 6: Retrieval Observability And Calibration

Purpose:

- Make retrieval quality measurable before adding automation.

Backend:

- Extend `memory_retrieval` metadata where needed:
  - vector backend used
  - embedding provider/model
  - raw distance if useful and safe
  - normalized score
  - schema hash match/mismatch
  - fallback reason
- Add audit or internal metadata for retrieval outcomes without logging secrets
  or full result rows.

Frontend:

- Keep the current SQL trace cards.
- Add only small visibility improvements if needed:
  - backend used: JSON/Python vs pgvector
  - top match score
  - schema mismatch warning

Tests:

- Assistant metadata remains secretless.
- Frontend trace remains compact and does not render raw JSON blobs.

Out of scope:

- Full analytics dashboard.

### Step 7: Retrieval Evaluation Fixtures

Purpose:

- Tune thresholds with repeatable examples instead of guesses.

Work:

- Add a small local evaluation fixture around Northwind-style questions.
- Measure:
  - hit rate
  - no-match rate
  - wrong-match/manual inspection rate
  - score distribution
- Keep this developer-facing at first.
- Use results to adjust `min_similarity` and `strong_similarity` only after
  evidence.

Tests/Checks:

- Eval command or script can run locally without real provider calls when using
  fake embeddings.
- Documentation explains how to run the eval and interpret output.

Out of scope:

- Online production analytics.

### Step 8: Phase 5 Smoke Docs And README Refresh

Purpose:

- Keep repo documentation aligned with the new retrieval architecture.

Docs:

- Update `README.md` with real embedding/pgvector status.
- Update backend smoke docs with:
  - embedding config
  - approval/backfill behavior
  - retrieval metadata expectations
- Update frontend smoke docs only if trace UI changes.
- Add migration notes for pgvector.

Verification:

```bash
uv run pytest
uv run ruff check src tests
uv run mypy src tests
npm --prefix frontend test
npm --prefix frontend run build
uv run alembic upgrade head
```

## Recommended Phase 5 Order

1. Create and review this Phase 5 plan.
2. Add real embedding provider support.
3. Add embedding backfill/retry service.
4. Add pgvector migration/storage.
5. Add pgvector retrieval service and fallback metadata.
6. Add retrieval observability and small trace improvements if needed.
7. Add retrieval evaluation fixtures.
8. Refresh smoke docs and README.

## Phase 5 Acceptance Criteria

Phase 5 can be considered complete when:

- Approved memories can be embedded with a real OpenAI-compatible provider.
- Failed/missing embeddings can be retried or backfilled.
- Retrieval can use pgvector for same-workspace, same-database approved
  memories.
- Retrieval falls back gracefully when embedding/vector infrastructure is
  missing.
- Assistant metadata clearly reports retrieval status and selected matches.
- SQL generation still produces fresh SQL and always runs validation plus
  bounded execution.
- Manual approval remains the only approval path.
- Full backend and frontend verification passes.

## Risks And Decisions

- **Embedding provider ownership:** Start with backend configuration. A
  workspace-level embedding provider UI can come later after the retrieval path
  is proven.
- **pgvector portability:** The local Docker image supports pgvector. Runtime
  fallback should still exist for environments without the extension.
- **Threshold quality:** Do not tune thresholds by feel. Add eval fixtures before
  changing defaults.
- **Memory misuse:** Approved memories are examples only. Direct SQL reuse is a
  later-phase decision.
- **Automation pressure:** Automatic approval should wait for retrieval
  observability, feedback signals, and judge quality to mature.

## Deferred Beyond Phase 5

- Automatic memory approval.
- User feedback learning loop.
- Direct SQL reuse/adaptation path for very high-similarity examples.
- LLM judge gating for generated SQL/answer quality.
- Chart spec generation and deterministic chart rendering.
- MCP server wrapper over stable backend capabilities.
