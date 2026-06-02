# Phase 4 RAG ADR

Status: accepted for Phase 4 implementation

This ADR defines how approved query memory retrieval should work while adding
embedding storage and prompt retrieval code.

## Context

Phase 3 created query memory candidates and a manual review UI. Phase 4 should
use only reviewed memories to improve SQL generation. The system must remain
safe when no memory is available, when embedding infrastructure is unavailable,
or when a retrieved example is only weakly related.

The current branch already added schema and routine snapshots, so memory
retrieval can record which metadata version was used when an answer was
generated.

## Decision Summary

- Store embeddings in the internal PostgreSQL platform database. The first
  storage slice uses a JSON fallback column so approval/review flow can be
  shipped before vector retrieval; the retrieval slice can migrate to `pgvector`
  once nearest-neighbor search is implemented.
- Add a dedicated embedding-provider abstraction instead of assuming every LLM
  provider can produce embeddings.
- Generate embeddings only for `approved` query memory records.
- Scope retrieval to the selected workspace and database connection.
- Treat `schema_hash` as a compatibility signal.
- Inject retrieved memories as examples in `memory_context`; do not directly
  execute old SQL.
- Keep SQL validation and bounded execution mandatory for every generated SQL.
- Keep manual approval as the only approval path for now.

## Embedding Provider

Phase 4 should introduce a small embedding abstraction that can support:

- OpenAI-compatible embedding endpoints.
- Future provider-specific embedding adapters.
- A fake deterministic embedding provider for tests.

Initial implementation should not require a separate frontend connection screen.
Use backend configuration for the default embedding provider first. A future UI
can add workspace-level embedding provider connections once the retrieval path is
proven.

Recommended initial config:

```env
EMBEDDING_PROVIDER_TYPE=openai_compatible
EMBEDDING_API_KEY=
EMBEDDING_BASE_URL=
EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_DIMENSIONS=1536
QUERY_MEMORY_TOP_K=5
QUERY_MEMORY_MIN_SIMILARITY=0.70
QUERY_MEMORY_STRONG_SIMILARITY=0.90
```

Local/test behavior:

- Tests should use a fake provider and should not call the network.
- If embedding config is missing locally, approving a memory can keep the
  candidate approved but mark embedding status as `pending` or `failed`.
- Missing embeddings must not break `/ask`; the pipeline should fall back to
  schema-first generation.

## Vector Store

Use the platform PostgreSQL database. Start with JSON-backed embedding storage
for the approval workflow, then introduce `pgvector` when retrieval needs
database-side similarity search.

Rationale:

- The project already runs PostgreSQL with pgvector support in Docker Compose,
  so the later vector-search migration can stay inside the platform DB.
- Keeping vectors inside the platform DB preserves tenant boundaries with the
  same transaction and migration model.
- JSON fallback storage keeps the initial approval path working even when the
  extension or SQLAlchemy vector type is not configured yet.
- A separate vector DB can be introduced later if scale requires it.

The retrieval migration should enable the extension if possible:

```sql
CREATE EXTENSION IF NOT EXISTS vector;
```

If `pgvector` is unavailable when retrieval is added, the app should fail
gracefully:

- The retrieval migration should document the pgvector requirement.
- Runtime retrieval should skip vector search and record a fallback reason.
- Core chat, SQL generation, validation, and execution must continue to work.

## Storage Model

Prefer a separate table instead of adding nullable vector columns directly to
`query_memory_candidates`.

Proposed table: `query_memory_embeddings`

Fields:

- `id`
- `workspace_id`
- `database_connection_id`
- `query_memory_candidate_id`
- `embedding_text`
- `embedding_json` for the initial storage slice.
- `embedding` or another vector-typed column when pgvector retrieval is added.
- `embedding_provider_type`
- `embedding_model`
- `embedding_dimensions`
- `status`: `pending`, `embedded`, `failed`
- `error_code`
- timestamps

Useful constraints/indexes:

- Unique candidate id, because each approved memory should have one current
  embedding in the first implementation.
- Index workspace id and database connection id.
- Vector index after the data volume justifies it. Start simple if needed.

The `embedding_text` should be stable and intentionally compact:

```text
Question: ...
SQL: ...
Explanation: ...
Tables: ...
Columns: ...
Dialect: ...
```

Do not embed full result rows.

## Eligibility

Only the following records are retrievable:

- `query_memory_candidates.status = approved`
- embedding status is `embedded`
- same workspace id
- same database connection id

Excluded:

- `candidate`
- `rejected`
- records from another workspace
- records from another database connection
- records with failed or missing embeddings

Schema hash policy:

- Same `schema_hash`: eligible normally.
- Different `schema_hash`: keep the match in retrieval metadata for
  observability, but exclude it from `memory_context` prompt injection. This
  prevents stale examples from steering SQL generation after a schema change.
- Later judge/safety work can use the mismatch metadata for more nuanced
  downgrade or repair behavior.

## Similarity Thresholds

Similarity decisions should use an application-level normalized score in the
`0.0` to `1.0` range. If the vector backend returns distance, convert it before
threshold checks. For cosine distance, use:

```text
similarity = 1 - distance
```

Use conservative initial defaults:

- `top_k = 5`
- `min_similarity = 0.70`
- `strong_similarity = 0.90`

Behavior:

- `score >= 0.90`: strong example. Include near the top of `memory_context`,
  when the schema hash is compatible, but still generate fresh SQL and run
  validation.
- `0.70 <= score < 0.90`: normal example. Include as few-shot context.
- `score < 0.70`: exclude from prompt context.
- No qualifying match: use `memory_context = none`.

The system should never directly execute prior SQL just because the score is
high.

Tuning rule:

- If good examples are often missed, lower `min_similarity` toward `0.60`.
- If wrong examples leak into prompts, raise `min_similarity` toward `0.75` or
  `0.80`.
- Lower `strong_similarity` only after observing real high-quality matches.

## Prompt Placement

Retrieved memories go into `memory_context` in `sql_generation.md`.

Each memory example should include:

- memory id
- similarity score
- original question
- approved SQL
- short explanation
- schema hash
- dialect/provider

Do not include:

- full result rows
- credentials
- user identifiers
- unrelated audit metadata

The prompt should say that memories are examples, not guaranteed answers.

## Pipeline Metadata

Assistant message metadata should include a `memory_retrieval` object:

```json
{
  "status": "used",
  "top_k": 5,
  "min_similarity": 0.7,
  "strong_similarity": 0.9,
  "matched_memory_ids": ["..."],
  "matches": [
    {
      "id": "...",
      "score": 0.82,
      "schema_hash": "...",
      "schema_hash_matches": true
    }
  ],
  "fallback_reason": null
}
```

Allowed statuses:

- `not_configured`
- `no_embedding`
- `no_match`
- `used`
- `failed`

This metadata powers debugging and later UI visibility.

## Failure Behavior

Embedding and retrieval failures must be non-blocking for chat:

- If embedding generation fails during approval, keep the approval state and
  store embedding status/error.
- If retrieval fails during `/ask`, record `memory_retrieval.status = failed`
  and continue with schema/routine context.
- Never expose provider secrets in errors or metadata.

## Implementation Order

1. Add embedding config and provider abstraction with fake test provider.
2. Add `query_memory_embeddings` model and migration.
3. Generate/update embedding when a candidate is approved.
4. Add service tests for embedding success/failure.
5. Add retrieval service scoped by workspace/database/status.
6. Inject retrieved examples into SQL generation prompt.
7. Record `memory_retrieval` metadata in assistant messages.
8. Add smoke docs and, later, UI visibility for retrieval metadata.

## Deferred

- Automatic memory approval.
- Direct SQL reuse.
- Candidate memory retrieval.
- User feedback based approval.
- Separate embedding provider connection UI.
- Routine-level semantic retrieval.
- Chart/visualization generation.
