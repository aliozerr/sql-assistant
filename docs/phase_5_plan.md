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
- Current backend/frontend state after the Phase 4 merge and initial
  retrieval-hardening review

The older Vanna plan lists query memory and similarity search as Phase 5. The
current codebase already completed the first safe slice of that work in Phase 4:
manual memory review, embedding records, JSON-backed similarity, approved
memory prompt injection, and trace metadata. Treat this Phase 5 plan as the
updated implementation plan for the next branch.

The retrieval-hardening review before broad Phase 5 implementation also found
cross-cutting fixes that should be handled before the pgvector slices:
read-only SQL validation hardening, LLM provider error normalization, secret
configuration checks, audit read-path cleanup, and frontend metadata cache
polish.

## Current Post-Phase-4 State

Implemented:

- Working `/ask` query loop with SQL generation, validation, bounded execution,
  answer synthesis, and assistant message metadata.
- Schema and routine snapshots with hashes and snapshot-first pipeline usage.
- Query memory candidates for successful query runs.
- Manual memory review API and frontend Memory review UI.
- Embedding storage records for approved memories.
- Embedding health fields on memory candidate responses.
- Idempotent embedding backfill endpoint for approved memories.
- Duplicate query memory candidate prevention by workspace, database, question,
  and SQL hash.
- Fake deterministic embedding provider for tests.
- JSON-backed embedding storage and Python-side similarity scoring.
- Approved-memory retrieval scoped to workspace and database connection.
- Similarity thresholds:
  - `query_memory_top_k = 5`
  - `query_memory_min_similarity = 0.70`
  - `query_memory_strong_similarity = 0.90`
- Bounded recent conversation context for follow-up questions.
- Deterministic `query_safety` metadata.
- Public assistant message metadata that exposes generated SQL and bounded
  result preview rows for the chat trace while keeping audit metadata
  hash-based and credential-free.
- Query execution timeout metadata that reports whether timeout enforcement was
  applied by the connector.
- Frontend SQL trace details for memory, history, and safety summaries.

Implemented during Phase 5:

- Local HTTP embedding provider calls for OpenAI-compatible local endpoints.
- Optional OpenAI-compatible managed embedding fallback.
- Stale embedding refresh when provider/model/dimensions/text change.
- PostgreSQL `pgvector` storage while keeping JSON compatibility fallback.
- `pgvector` retrieval for approved memories with JSON/Python fallback.
- Retrieval backend and top-score visibility in SQL trace metadata/UI.
- Developer-facing Northwind-style retrieval evaluation fixture with
  paraphrased probe questions and strong-hit metrics.
- Runtime hardening from the pre-merge judge review:
  - embedding config value/range validation
  - boolean embedding value rejection
  - stale embedding preservation when refresh providers fail
  - pgvector empty-result fallback to JSON/Python retrieval
  - non-blocking retrieval failure handling in the chat pipeline
  - schema-mismatched memories excluded from prompt context while retained in
    metadata
  - public frontend trace/error display without raw provider/internal error
    codes
  - pgvector index decision documented as deferred until vector dimensions are
    fixed per deployment

Still intentionally not implemented:

- Workspace-level embedding provider connection UI.
- Scheduled background worker infrastructure for embeddings.
- Retrieval evaluation dashboard or production analytics.
- Automatic memory approval.
- Direct SQL reuse from memory.
- LLM judge gating.
- Chart/visualization generation.

## Phase 5 Goal

Move from a functional retrieval prototype to a production-ready approved-memory
retrieval foundation.

The goal is not to make the assistant fully autonomous. Phase 5 should make
retrieval real, measurable, and operationally safe:

1. Add platform-managed real embedding provider support while keeping the fake
   provider for tests.
2. Keep embedding retry/backfill operational and ready for a real provider.
3. Move retrieval from JSON/Python similarity to PostgreSQL `pgvector`.
4. Add retrieval observability and calibration data.
5. Keep manual approval, fresh SQL generation, validation, and bounded execution
   as mandatory safeguards.

## Embedding Provider Strategy

Phase 5 should be local-first and platform-managed.

The application should not ask ordinary workspace users to provide a separate
embedding API key or choose embedding dimensions. Users already manage LLM
provider credentials and database connections; adding an embedding-provider
setup step would make the product harder to use and easier to misconfigure.

Instead, embedding should be an operator/admin concern configured at deployment
time. The backend owns the default embedding provider and uses it for approved
query memories and incoming question embeddings. Future enterprise/self-hosted
deployments can expose this through admin settings, but that is not part of
Phase 5.

Supported provider modes should be:

- `fake`: deterministic provider for tests and local unit coverage.
- `local_http`: local or self-hosted embedding service reached over HTTP.
- `openai_compatible`: optional managed fallback for providers exposing an
  OpenAI-style embeddings API.

Recommended initial config examples:

```env
EMBEDDING_PROVIDER_TYPE=local_http
EMBEDDING_BASE_URL=http://embedding-service:8080
EMBEDDING_MODEL=BAAI/bge-m3
EMBEDDING_DIMENSIONS=1024
```

```env
EMBEDDING_PROVIDER_TYPE=openai_compatible
EMBEDDING_API_KEY=
EMBEDDING_BASE_URL=https://api.openai.com/v1
EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_DIMENSIONS=1536
```

Implementation preference:

- Prefer `local_http` as the first production-oriented path.
- Keep `openai_compatible` as an optional fallback, not as the only production
  path.
- Keep embedding generation outside the main FastAPI process when running local
  models. A separate service/container avoids loading the model once per API
  worker and keeps backend startup predictable.
- Do not store embedding API keys, local service secrets, or raw provider error
  bodies in database metadata.

## Recommended Local Models

Phase 5 should start with one strong local model and keep a lighter fallback
documented.

Primary local candidate:

- `BAAI/bge-m3`
  - Good default for multilingual retrieval.
  - Better fit for Turkish/English mixed questions than English-only small
    sentence-transformer models.
  - Suitable for RAG-style dense retrieval.

Lower-resource fallback:

- `intfloat/multilingual-e5-small`
  - Smaller and easier to run on modest CPU-only hosts.
  - Useful when latency or memory is more important than peak retrieval quality.

Managed fallback:

- `text-embedding-3-small`
  - Cheap managed option when local hosting is not available.
  - Should be configured by the platform operator, not by ordinary workspace
    users.

The project should avoid tuning thresholds around a single provider assumption.
Evaluation fixtures should compare candidate models before changing defaults.

## Local Compute Expectations

Embedding models are much lighter than generative LLMs, but they still affect
latency and memory usage.

Local development and small demos:

- 2-4 vCPU.
- 4-8 GB RAM.
- CPU-only is acceptable for low traffic.
- Backfill should use small batches.

Small production VM:

- 4 vCPU.
- 8-16 GB RAM.
- CPU-only can work for low/medium traffic if the embedding service is separate
  and batch sizes are controlled.
- GPU is not mandatory for the first deployment, but latency should be measured.

Higher-throughput production:

- Run embedding as a separate service.
- Prefer a small GPU such as T4, L4, A10-class hardware, or an equivalent
  managed embedding endpoint.
- Batch backfill jobs and rate-limit retries.

The initial live deployment can run local embeddings on the same VM only if
traffic is modest and the embedding service is isolated from the API process.
If chat latency becomes unstable, move the embedding service to a separate VM or
managed provider.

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
  - platform-managed embedding provider first
  - local-first embedding service before user-facing provider UI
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

### Step 2: Local Embedding Provider Contract

Purpose:

- Replace the fake-only embedding path with a platform-managed provider contract
  that can support local models first and managed providers later.

Backend:

- Extend `embedding_service.py` with a `local_http` adapter.
- Use existing `Settings` fields:
  - `EMBEDDING_PROVIDER_TYPE`
  - `EMBEDDING_BASE_URL`
  - `EMBEDDING_MODEL`
  - `EMBEDDING_DIMENSIONS`
- Keep `fake` provider for tests and local deterministic behavior.
- Add timeout/error handling.
- Store provider/model/dimensions in `query_memory_embeddings`.
- Never store raw provider errors in metadata.

Tests:

- Fake provider remains deterministic.
- Local HTTP request payload is formed correctly with mocked HTTP.
- Provider errors mark embedding status as `failed`.
- Missing config remains non-blocking.

Out of scope:

- Frontend UI for embedding provider connections.
- Per-workspace embedding provider selection.

### Step 2b: Optional OpenAI-Compatible Embedding Adapter

Purpose:

- Support cheap managed embedding providers without making them the only
  production path.

Backend:

- Add an `openai_compatible` adapter for embeddings.
- Use `EMBEDDING_API_KEY`, `EMBEDDING_BASE_URL`, `EMBEDDING_MODEL`, and
  `EMBEDDING_DIMENSIONS`.
- Keep API keys deployment-level, not user-facing.
- Normalize provider failures to secretless error codes.

Tests:

- Request payload is formed correctly with mocked HTTP.
- Non-JSON or malformed provider responses fail safely.
- Missing API key/base URL is non-blocking for chat and marks embedding work as
  failed/not configured.

### Step 3: Embedding Backfill And Retry Workflow

Purpose:

- Make approved memories recover from missing or failed embeddings after config
  is added or provider outages resolve.
- This base API/service slice already exists after the retrieval-hardening
  review. Phase 5 should extend it only where real provider or vector storage
  behavior requires it.

Backend:

- Maintain service functions to list approved memories with:
  - no embedding record
  - `failed` embedding
  - stale provider/model/dimensions metadata
- Maintain the idempotent backfill function that generates embeddings in
  batches.
- Record result counts:
  - attempted
  - embedded
  - failed
  - skipped
- Keep failures non-blocking and secretless.

Developer UX:

- The backend endpoint is the current manual invocation path.
- Add a CLI/command entrypoint only if repeated operational use proves the API
  flow too awkward.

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
  - vector index after embedding dimensions are fixed per deployment; the
    current generic `vector` column intentionally stays unindexed because
    pgvector cannot build ANN indexes on dimensionless vectors
- Record a fallback reason if pgvector is unavailable in a runtime environment.

Tests:

- Alembic upgrade/downgrade works on the project PostgreSQL image.
- Existing approved memory embedding rows survive migration.
- Retrieval can skip vector search gracefully if vector storage is unavailable.
- Vector indexing remains deferred until the project chooses a fixed embedding
  dimension or introduces dimension-specific vector columns.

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

- Assistant metadata remains bounded and credential-free; generated SQL and
  preview rows are user-visible trace data, while audit metadata keeps hashes
  and aggregate execution fields.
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
  - strong-hit rate
  - wrong-match/manual inspection rate
  - score distribution
- Use paraphrased `probe_question` inputs rather than only exact candidate
  questions, so the fixture is less self-matching and less optimistic.
- Keep this developer-facing at first.
- Use results to adjust `min_similarity` and `strong_similarity` only after
  evidence.

Tests/Checks:

- Eval command or script can run locally without real provider calls when using
  fake embeddings.
- Documentation explains how to run the eval and interpret hit/no-match,
  strong-hit, and score distribution output.

Out of scope:

- Online production analytics.

### Step 8: Phase 5 Smoke Docs And README Refresh

Purpose:

- Keep repo documentation aligned with the new retrieval architecture.

Docs:

- Update `README.md` with local embedding, optional managed embedding, and
  pgvector status.
- Update backend smoke docs with:
  - embedding config
  - local embedding service expectations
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
2. Add `local_http` embedding provider contract.
3. Add optional OpenAI-compatible embedding adapter.
4. Confirm embedding backfill/retry behavior against real provider paths.
5. Add pgvector migration/storage.
6. Add pgvector retrieval service and fallback metadata.
7. Add retrieval observability and small trace improvements if needed.
8. Add retrieval evaluation fixtures with paraphrased probes and strong-hit
   reporting.
9. Refresh smoke docs and README.

## Recommended PR / Commit Slices

Keep Phase 5 in small reviewable commits:

1. `Document embedding provider strategy`
   - Local-first/platform-managed decision.
   - Model candidates and compute expectations.
   - Revised implementation order.

2. `Add local embedding provider adapter`
   - `local_http` provider contract.
   - Mocked HTTP tests.
   - Secretless error handling.

3. `Add OpenAI-compatible embedding fallback`
   - Optional managed adapter.
   - Mocked HTTP tests.
   - Config/error validation.

4. `Validate embedding backfill with real providers`
   - Missing/failed/stale retry behavior.
   - Workspace/database isolation.
   - Batch/count metadata.

5. `Add pgvector embedding storage`
   - Alembic migration.
   - Vector column/table update.
   - JSON compatibility fallback.

6. `Use pgvector retrieval for approved memories`
   - Same workspace/database eligibility.
   - Top-k and threshold filtering.
   - Runtime fallback metadata.

7. `Expose retrieval observability`
   - Retrieval backend metadata.
   - Score/schema-hash trace details.
   - Minimal frontend trace update if useful.

8. `Add retrieval evaluation fixtures`
   - Northwind-style examples.
   - Hit/no-match/strong-hit/score distribution output.

9. `Refresh Phase 5 docs and smoke checks`
   - README.
   - Backend smoke.
   - Phase 5 completion notes.

## Phase 5 Acceptance Criteria

Phase 5 can be considered complete when:

- Approved memories can be embedded with a platform-managed local provider.
- Approved memories can optionally be embedded with an OpenAI-compatible
  fallback provider.
- Failed/missing embeddings can be retried or backfilled.
- Retrieval can use pgvector for same-workspace, same-database approved
  memories.
- Retrieval falls back gracefully when embedding/vector infrastructure is
  missing.
- Assistant metadata clearly reports retrieval status and selected matches.
- Schema-mismatched memory matches are visible in metadata but are not injected
  into SQL generation prompts.
- Retrieval evaluation reports hit rate, no-match rate, strong-hit rate, and
  per-case scores.
- SQL generation still produces fresh SQL and always runs validation plus
  bounded execution.
- Manual approval remains the only approval path.
- Full backend and frontend verification passes.

## Risks And Decisions

- **Embedding provider ownership:** Embedding is platform-managed in Phase 5.
  Ordinary users should not have to connect an embedding API key. A
  workspace-level or admin UI can come later after the retrieval path is proven.
- **Local model hosting:** Prefer a separate local embedding service/container.
  Loading local models directly inside each FastAPI worker risks slow startup
  and duplicated memory usage.
- **Model choice:** Start with `BAAI/bge-m3` as the primary local candidate and
  keep `intfloat/multilingual-e5-small` as a lower-resource fallback. Confirm
  quality with eval fixtures before tuning thresholds.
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
