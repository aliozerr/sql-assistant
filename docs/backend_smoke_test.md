# Backend Smoke Test

Use this checklist after starting the local API to confirm the backend setup is
ready for frontend integration.

## Prerequisites

```bash
docker compose up -d postgres
uv run alembic upgrade head
uv run sql-assistant
```

The API should be available at `http://127.0.0.1:8000`.

If query memory retrieval is being tested, start a local OpenAI-compatible
embedding service and set:

```env
EMBEDDING_PROVIDER_TYPE=local_http
EMBEDDING_BASE_URL=http://127.0.0.1:1234/v1
EMBEDDING_MODEL=text-embedding-bge-m3
EMBEDDING_DIMENSIONS=1024
```

Visualization is default-disabled. To smoke test LLM-planned chart metadata, set:

```env
VISUALIZATION_PLANNER_ENABLED=true
VISUALIZATION_PLANNER_LLM_ENABLED=true
VISUALIZATION_PLANNER_MAX_RESULT_ROWS=5
VISUALIZATION_PLANNER_MAX_TOKENS=300
VISUALIZATION_PLANNER_TIMEOUT_SECONDS=0.7
OPENAI_COMPATIBLE_JSON_MODE_ENABLED=false
QUERY_PIPELINE_TIMEOUT_SECONDS=4
SQL_GENERATION_MAX_TOKENS=1600
SQL_GENERATION_TIMEOUT_SECONDS=2.8
QUERY_EXECUTION_TIMEOUT_SECONDS=1
ANSWER_SYNTHESIS_TIMEOUT_SECONDS=0.8
```

Keep row and token caps small for free-tier providers. The deterministic profiler
only prepares bounded, typed input; chart selection comes from the LLM planner.

## 1. Health

```bash
curl -s http://127.0.0.1:8000/health
```

Expected: `status` is `ok`.

## 2. Register And Login

```bash
curl -s -X POST http://127.0.0.1:8000/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"smoke@example.com","password":"Correct-password1!","full_name":"Smoke User"}'
```

```bash
ACCESS_TOKEN=$(curl -s -X POST http://127.0.0.1:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"smoke@example.com","password":"Correct-password1!"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['access_token'])")
```

```bash
curl -s http://127.0.0.1:8000/auth/me \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Expected: the current user response contains `smoke@example.com`.

## 3. Create Workspace And Session

```bash
WORKSPACE_ID=$(curl -s -X POST http://127.0.0.1:8000/workspaces \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -d '{"name":"Smoke Workspace"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['id'])")
```

```bash
SESSION_ID=$(curl -s -X POST http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/sessions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -d '{"title":"Smoke chat"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['id'])")
```

```bash
curl -s http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/sessions/$SESSION_ID \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Expected: the session response contains `Smoke chat`.

## 4. Workspace Invitations

Create a member invitation:

```bash
INVITATION_TOKEN=$(curl -s -X POST http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/invitations \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -d '{"email":"invitee@example.com","role":"member"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['invitation_token'])")
```

List invitations:

```bash
curl -s http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/invitations \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Fetch public invitation details:

```bash
curl -s http://127.0.0.1:8000/workspace-invitations/$INVITATION_TOKEN
```

Expected: create returns a one-time raw token, list responses never include raw
tokens, and public lookup returns workspace name, invited email, role, status,
and expiration without secret data. When SMTP is configured, creating an
invitation also sends an email containing the frontend invite link.

Accepted `member` invitations grant workspace access but not setup ownership:
members can list existing LLM provider and database connections for chat use,
while create, update, test, delete, metadata discovery, audit review, and memory
review remain owner/admin operations.

List workspace members:

```bash
curl -s http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/members \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Expected: owner/admin users receive member id, user id, email, full name, role,
and timestamps without provider or database secrets.

Workspace owners can change non-owner member roles and remove non-owner members:

```bash
curl -s -X PATCH http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/members/$MEMBERSHIP_ID \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -d '{"role":"admin"}'
```

```bash
curl -s -X DELETE http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/members/$MEMBERSHIP_ID \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Expected: owner membership cannot be mutated or removed, admins/members cannot
mutate memberships, and successful mutations create workspace member audit
events.

## 5. Check Provider Capabilities

```bash
curl -s http://127.0.0.1:8000/capabilities/providers
```

Expected: response includes LLM providers and database providers.

## 6. Create Connections

```bash
LLM_PROVIDER_ID=$(curl -s -X POST http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/llm-providers \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -d '{"name":"Smoke OpenAI","provider_type":"openai","api_key":"replace-with-api-key","default_model":"gpt-4.1-mini"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['id'])")
```

```bash
DATABASE_CONNECTION_ID=$(curl -s -X POST http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/database-connections \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -d '{"name":"Smoke SQLite","provider_type":"sqlite","database_name":"/tmp/sql-assistant-smoke.db"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['id'])")
```

Expected: both commands print a UUID.

For collaborative workspaces, create these connections as an owner/admin before
asking invited members to use chat. The connection target must be reachable by
the backend service. Local SQLite file paths are suitable for local development
only unless the file exists on the backend host.

## 7. Discover Metadata And Audit Logs

```bash
curl -s http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/database-connections/$DATABASE_CONNECTION_ID/schema \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

```bash
curl -s http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/database-connections/$DATABASE_CONNECTION_ID/routines \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

```bash
curl -s http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/audit-logs \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Expected: metadata endpoints return JSON responses, and audit logs include
workspace/session/connection events. If the SQLite file does not exist or is not
readable, the metadata endpoint should return a controlled error response rather
than an application crash.

The schema response should include `snapshot_source` and `schema_hash`. The
routines response should include `snapshot_source` and `routine_hash`. A second
request without `refresh=true` should use the cached snapshot when one exists.

## 8. Ask A Chat Question

This step requires the LLM provider credentials and SQLite database path to be
valid for the local environment.

```bash
curl -s -X POST http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/sessions/$SESSION_ID/ask \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -d '{"question":"Show the first 5 rows from a safe table","llm_provider_connection_id":"'"$LLM_PROVIDER_ID"'","database_connection_id":"'"$DATABASE_CONNECTION_ID"'"}'
```

Expected: the response contains both `user_message` and `assistant_message`.
For successful read-only SQL runs, assistant metadata includes
`query_pipeline_status`, `schema_source`, `schema_hash`, `memory_retrieval`,
`conversation_context`, `sql_generation`, `sql_validation`, `query_safety`,
`quality_judge`, `visualization`, `sql_execution_status`, and `sql_execution`.

With visualization disabled, `visualization.status` should be `table_only` with
a disabled fallback reason. With visualization enabled, the metadata may contain
`status=chart` only after backend validation of the planner JSON; invalid
planner output should still return the chat answer and table fallback metadata.

Capture the assistant message id:

```bash
ASSISTANT_MESSAGE_ID=$(curl -s http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/sessions/$SESSION_ID/messages \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  | python -c "import sys,json; data=json.load(sys.stdin); assistants=[m for m in data if m['role']=='assistant']; print(assistants[-1]['id'] if assistants else '')")
```

Record useful feedback:

```bash
curl -s -X PUT http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/sessions/$SESSION_ID/messages/$ASSISTANT_MESSAGE_ID/feedback \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -d '{"rating":"positive","reason":"correct"}'
```

Fetch feedback:

```bash
curl -s http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/sessions/$SESSION_ID/messages/$ASSISTANT_MESSAGE_ID/feedback \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Expected: feedback is scoped to the assistant message, returns the selected
rating/reason, and creates a `chat_message.feedback_recorded` audit event.

## 9. Review Query Memory Candidates

```bash
curl -s "http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/query-memory/candidates?status=candidate" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Filter by advisory review queue:

```bash
curl -s "http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/query-memory/candidates?status=candidate&review_filter=approval_candidate" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

If the previous chat question produced a successful query memory candidate,
capture its id:

```bash
QUERY_MEMORY_CANDIDATE_ID=$(curl -s "http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/query-memory/candidates?status=candidate" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  | python -c "import sys,json; data=json.load(sys.stdin); print(data[0]['id'] if data else '')")
```

Approve the candidate:

```bash
curl -s -X PATCH http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/query-memory/candidates/$QUERY_MEMORY_CANDIDATE_ID \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -d '{"status":"approved","review_note":"Smoke approved"}'
```

Expected: candidate list returns secretless question, SQL, answer, generation
metadata, execution metadata, feedback summary, review metadata with advisory
recommendation, `review_metadata.health`, and embedding fields such as
`embedding_status` and `embedding_error_code`. Positive feedback can make the
advisory recommendation move toward `approve_candidate`, but the review PATCH
is still required for any status change. The review PATCH returns the updated
status and creates a `query_memory_candidate.reviewed` audit event.
When embedding provider settings are not configured, approval should still
succeed and the audit metadata may report `embedding_status` as `failed`.

Backfill missing or failed approved-memory embeddings:

```bash
curl -s -X POST http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/query-memory/embeddings/backfill \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Expected: the response includes `attempted`, `embedded`, `failed`, and `skipped`
counts. Backfill is idempotent: already embedded records are skipped, and
provider/configuration failures remain non-blocking.

Recalculate bounded query memory review health and recommendations:

```bash
uv run sql-assistant-recalculate-query-memory --workspace-id $WORKSPACE_ID --status approved --limit 100
```

Expected: the command prints secretless JSON with `inspected`, `updated`,
workspace id, optional database connection id, selected status, limit, and
maintenance run id. It records a `query_memory_review_recalculation`
maintenance run and a `query_memory_review.recalculated` audit event without
raw prompts, provider keys, database credentials, or result rows.

## 10. Phase 4 Metadata Checks

After asking at least one question, fetch messages:

```bash
curl -s http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/sessions/$SESSION_ID/messages \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Expected: assistant message metadata is bounded, credential-free, and includes:

- `memory_retrieval.status`
- `memory_retrieval.backend`
- `conversation_context.status`
- `query_safety.status`
- `query_safety.warnings`
- `quality_judge.status`
- `quality_judge.score`
- `quality_judge.warnings`
- `sql_generation.sql`
- `sql_generation.sql_hash`
- `sql_execution.columns`
- bounded `sql_execution.rows`
- `schema_source` and `schema_hash`
- `sql_execution.timeout_seconds` and `sql_execution.timeout_enforced`, when a
  query was executed

If no approved embedded memory exists, `memory_retrieval.status` should be a
cold-start value such as `no_embedding`, `no_match`, or `not_configured`.

## 11. Metrics Summary

After at least one chat question has run, fetch workspace metrics:

```bash
curl -s http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/metrics/summary \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Expected: the response is scoped to the workspace and contains aggregate,
secretless metrics only:

- `totals.event_count`
- `totals.succeeded_count`
- `totals.failed_count`
- `totals.skipped_count`
- `totals.success_rate`
- `totals.average_duration_ms`
- `totals.input_tokens`
- `totals.output_tokens`
- `totals.total_tokens`
- `status_counts`
- `operation_counts`
- `operation_summaries`
- `model_summaries`
- `daily_usage`

The response must not include provider keys, database credentials, raw prompt
text, raw result rows, or cost estimates. Unknown token values should remain
`null` rather than being guessed.

Verify non-member access is denied by calling the same endpoint with a token
from a user who is not in the workspace.

Expected: the response status is `403`.

## 12. Operational Status

After running one or more maintenance commands, fetch workspace operational
status:

```bash
curl -s http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/operations/status \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Expected: the response is owner/admin-only, workspace-scoped, and contains a
bounded list of recent maintenance runs:

- `workspace_id`
- `maintenance_runs[].id`
- `maintenance_runs[].task_name`
- `maintenance_runs[].status`
- `maintenance_runs[].started_at`
- `maintenance_runs[].completed_at`
- `maintenance_runs[].summary`
- `maintenance_runs[].error_code`

The response must not include provider keys, encrypted secrets, database
credentials, SMTP secrets, raw prompts, or maintenance metadata that may contain
operator-only details.

Verify non-member access is denied by calling the same endpoint with a token
from a user who is not in the workspace.

Expected: the response status is `403`.

## 13. Phase 5 pgvector Retrieval

Phase 5 moves approved-memory retrieval toward PostgreSQL `pgvector`. The local
compose image is expected to support the extension. In managed PostgreSQL,
enable the `vector` extension before migrations if the application migration
role cannot create extensions.

```bash
docker compose exec postgres psql -U postgres -d sql_assistant -c "CREATE EXTENSION IF NOT EXISTS vector;"
```

```bash
docker compose exec postgres psql -U postgres -d sql_assistant -c "\dx vector"
```

Expected: the `vector` extension is listed. If it is unavailable in a runtime
environment, Phase 5 retrieval should keep a graceful fallback path.

The Phase 5 vector storage migration should also be at head:

```bash
uv run alembic current
```

Expected: the current revision is the latest Alembic head. ANN vector indexing
is intentionally deferred while the app supports configurable embedding
dimensions.

After at least one approved memory has an embedded vector, ask a similar chat
question and inspect the assistant message metadata:

```bash
curl -s http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/sessions/$SESSION_ID/messages \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Expected: `memory_retrieval.backend` is `pgvector` when vector retrieval ran, or
`json_python` with a fallback reason when pgvector was unavailable.

## 14. Retrieval Evaluation Fixture

Run the local Northwind-style retrieval evaluation:

```bash
uv run sql-assistant-evaluate-memory --top-k 5
```

Expected: the command prints JSON with provider/model/dimensions, hit rate,
no-match rate, strong-hit rate, average top score, and per-case matches. The
built-in cases use paraphrased probe questions, so treat low scores as a real
calibration signal rather than a test bug.

Run the deterministic recommendation policy fixture:

```bash
uv run sql-assistant-evaluate-memory --recommendations-only
```

Expected: the command prints JSON with pass rate, false allow/reject counts,
warning count, average score, and per-case recommendation outcomes.

## 15. LLM Judge Evaluation Fixture

Run the local judge contract fixture:

```bash
uv run sql-assistant-evaluate-judge
```

Expected: the command prints JSON with action accuracy, false-allow rate,
false-reject rate, warning count, error count, average score, and per-case
results. The fixture parses saved judge outputs and does not call an external
LLM provider.

## 16. Audit Retention

Run the audit retention command with a short window in a disposable local
environment:

```bash
uv run sql-assistant-prune-audit-logs --retention-days 1
```

Expected: the command prints a bounded deletion summary and can be re-run
safely. It should not delete query memory or connection records.
