# SQL Assistant

Provider-agnostic LLM data assistant platform.

SQL Assistant is a secure, multi-tenant backend for a data assistant product. A
user signs in, creates or selects a workspace, connects provider/database
configuration under that workspace, and starts workspace-scoped chat sessions.
The query engine generates read-only SQL, validates it, executes bounded
queries, synthesizes answers, and records approved Vanna-style query memories so
successful question-SQL examples can be reused safely.

## What Exists Today

- Password authentication with JWT access tokens and hashed refresh tokens.
- User registration, email verification, login, token refresh, logout, and
  current-user lookup.
- SMTP delivery for email verification codes.
- Workspace creation, listing, and deletion.
- Workspace role foundation with owner/admin/member role hierarchy.
- Workspace-scoped chat session creation, listing, lookup, and deletion.
- Workspace-scoped chat messages, clear-chat support, and SQL question answering.
- Workspace-scoped encrypted LLM provider connections.
- Workspace-scoped encrypted database connections.
- Provider capability endpoint for frontend connection forms.
- Database connection testing plus cached schema and stored routine discovery.
- Read-only SQL generation, validation, bounded execution, and answer
  synthesis.
- Query memory candidate capture, manual approval/rejection, embedding storage,
  embedding backfill, pgvector-backed retrieval, and approved-memory retrieval
  for SQL generation examples.
- Deterministic answer quality metadata, SQL safety warnings, and user feedback
  capture for assistant answers.
- Feedback-aware memory review recommendations that guide manual approval
  without changing candidate status automatically.
- Platform-managed embedding provider support for fake, local HTTP, and
  OpenAI-compatible embedding endpoints.
- Bounded recent-conversation context for follow-up questions.
- Deterministic query safety metadata for schema reference checks.
- Workspace audit log endpoint for owner/admin users.
- React/Vite frontend for auth, workspace setup, connections, metadata, audit
  logs, chat, SQL trace details, and memory review.
- PostgreSQL-based internal platform database with Alembic migrations.
- Local Docker Compose setup for PostgreSQL with pgvector support.

Google OAuth, automatic memory approval, direct SQL reuse, LLM judge gating,
LLM-based answer judging, and chart generation are intentionally not
implemented yet.

## Architecture

There are two different database concepts:

- Internal platform database: PostgreSQL owned by this application. It stores
  users, workspaces, refresh tokens, chat sessions, chat messages, audit logs,
  provider/database connection metadata, metadata snapshots, and query memory.
- User-connected databases: external databases connected by users later, such as
  PostgreSQL, MySQL, SQL Server, or SQLite. These are separate from the internal
  platform database.

Workspace is the main tenant boundary. Provider keys, database connections, chat
sessions, query memory, and audit events should be scoped to a workspace.

## Stack

- Python 3.12
- FastAPI
- Pydantic
- SQLAlchemy
- Alembic
- PostgreSQL with pgvector
- React
- TypeScript
- Vite
- `uv` for package and environment management
- `pytest`, `ruff`, and `mypy` for validation

## Local Setup

Install dependencies:

```bash
uv sync --locked
```

Create local environment file:

```bash
cp .env.example .env
```

Generate a strong local JWT secret and put it in `.env`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Start PostgreSQL:

```bash
docker compose up -d postgres
```

The container listens on PostgreSQL's default `5432` port internally, but it is
published on host port `5433` to avoid conflicts with an existing local
PostgreSQL installation. The local `DATABASE_URL` uses port `5433`.

Run migrations:

```bash
uv run alembic upgrade head
```

Start the API:

```bash
uv run sql-assistant
```

The API starts on `http://127.0.0.1:8000`.

Start the frontend:

```bash
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5174
```

The frontend starts on `http://127.0.0.1:5174`.

## Email Verification

Registration creates a six-digit email verification code. In local/test
environments the code may also be returned to the frontend for easier testing.
When SMTP is configured, the backend sends the code by email.

Example Gmail SMTP configuration:

```env
EMAIL_VERIFICATION_CODE_EXPIRE_MINUTES=15
EMAIL_FROM_ADDRESS=your-address@gmail.com
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=your-address@gmail.com
SMTP_PASSWORD=your-google-app-password
SMTP_USE_TLS=true
```

For Gmail, `SMTP_PASSWORD` must be a Google App Password, not the normal Google
account password.

## Embeddings And Retrieval

Query memory embeddings are platform-managed. Ordinary workspace users connect
LLM providers and databases, but they do not need to configure a separate
embedding provider.

For local development, the default `.env.example` expects an OpenAI-compatible
local embedding endpoint such as LM Studio:

```env
EMBEDDING_PROVIDER_TYPE=local_http
EMBEDDING_BASE_URL=http://127.0.0.1:1234/v1
EMBEDDING_MODEL=text-embedding-bge-m3
EMBEDDING_DIMENSIONS=1024
QUERY_MEMORY_TOP_K=5
QUERY_MEMORY_MIN_SIMILARITY=0.70
QUERY_MEMORY_STRONG_SIMILARITY=0.90
```

The hard-coded defaults in `src/sql_assistant/core/config.py` are fallback
values, not the recommended local model. Keep `.env` aligned with the embedding
service you are actually serving. For LM Studio with `text-embedding-bge-m3`,
use `EMBEDDING_MODEL=text-embedding-bge-m3` and
`EMBEDDING_DIMENSIONS=1024`; otherwise the backend will reject provider
responses with an unexpected-dimensions error.

The internal PostgreSQL database stores embeddings in JSON for compatibility
and in a `pgvector` column for database-side nearest-neighbor retrieval. If the
vector column or extension is unavailable, retrieval falls back to the JSON
path and records a fallback reason in assistant metadata. Vector ANN indexing is
deferred until embedding dimensions are fixed per deployment; pgvector cannot
index the current dimensionless `vector` column.

Run the local retrieval evaluation fixture with:

```bash
uv run sql-assistant-evaluate-memory --top-k 5
```

Use the output hit rate, no-match rate, strong-hit rate, top scores, and
per-case matches to compare embedding models before changing similarity
thresholds. The built-in fixture uses paraphrased probe questions so results are
less optimistic than exact self-matches.

## API Overview

Health:

```text
GET /health
```

Authentication:

```text
POST /auth/register
POST /auth/verify-email
POST /auth/verify-email/resend
POST /auth/login
POST /auth/refresh
POST /auth/logout
GET  /auth/me
```

Workspaces:

```text
POST /workspaces
GET  /workspaces
DELETE /workspaces/{workspace_id}
```

Chat sessions:

```text
POST /workspaces/{workspace_id}/sessions
GET  /workspaces/{workspace_id}/sessions
GET  /workspaces/{workspace_id}/sessions/{chat_session_id}
DELETE /workspaces/{workspace_id}/sessions/{chat_session_id}
```

Chat messages and questions:

```text
GET    /workspaces/{workspace_id}/sessions/{chat_session_id}/messages
POST   /workspaces/{workspace_id}/sessions/{chat_session_id}/messages
DELETE /workspaces/{workspace_id}/sessions/{chat_session_id}/messages
POST   /workspaces/{workspace_id}/sessions/{chat_session_id}/ask
GET    /workspaces/{workspace_id}/sessions/{chat_session_id}/messages/{message_id}/feedback
PUT    /workspaces/{workspace_id}/sessions/{chat_session_id}/messages/{message_id}/feedback
```

Capabilities:

```text
GET /capabilities/providers
```

LLM provider connections:

```text
POST /workspaces/{workspace_id}/llm-providers
GET  /workspaces/{workspace_id}/llm-providers
PATCH /workspaces/{workspace_id}/llm-providers/{llm_provider_connection_id}
POST /workspaces/{workspace_id}/llm-providers/{llm_provider_connection_id}/test
DELETE /workspaces/{workspace_id}/llm-providers/{llm_provider_connection_id}
```

Database connections:

```text
POST /workspaces/{workspace_id}/database-connections
GET  /workspaces/{workspace_id}/database-connections
PATCH /workspaces/{workspace_id}/database-connections/{database_connection_id}
POST /workspaces/{workspace_id}/database-connections/{database_connection_id}/test
GET  /workspaces/{workspace_id}/database-connections/{database_connection_id}/schema
GET  /workspaces/{workspace_id}/database-connections/{database_connection_id}/routines
DELETE /workspaces/{workspace_id}/database-connections/{database_connection_id}
```

Audit logs:

```text
GET /workspaces/{workspace_id}/audit-logs
```

Query memory:

```text
GET  /workspaces/{workspace_id}/query-memory/candidates
POST /workspaces/{workspace_id}/query-memory/embeddings/backfill
PATCH /workspaces/{workspace_id}/query-memory/candidates/{candidate_id}
```

Users create workspaces explicitly after registration/login. A default workspace
is not auto-created.

## Smoke Test

Health:

```bash
curl http://127.0.0.1:8000/health
```

Register:

```bash
curl -s -X POST http://127.0.0.1:8000/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"test@example.com","password":"Correct-password1!","full_name":"Test User"}'
```

Verify email with the code from the email or local response:

```bash
curl -s -X POST http://127.0.0.1:8000/auth/verify-email \
  -H "Content-Type: application/json" \
  -d '{"email":"test@example.com","code":"123456"}'
```

Capture an access token:

```bash
ACCESS_TOKEN=$(curl -s -X POST http://127.0.0.1:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"test@example.com","password":"Correct-password1!"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['access_token'])")
```

Check current user:

```bash
curl -s http://127.0.0.1:8000/auth/me \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Create a workspace:

```bash
WORKSPACE_ID=$(curl -s -X POST http://127.0.0.1:8000/workspaces \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -d '{"name":"Demo Workspace"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['id'])")
```

Create a chat session:

```bash
SESSION_ID=$(curl -s -X POST http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/sessions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -d '{"title":"First analysis chat"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['id'])")
```

List chat sessions:

```bash
curl -s http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/sessions \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

List supported providers and connection form fields:

```bash
curl -s http://127.0.0.1:8000/capabilities/providers
```

Create an LLM provider connection:

```bash
LLM_PROVIDER_ID=$(curl -s -X POST http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/llm-providers \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -d '{"name":"OpenAI","provider_type":"openai","api_key":"replace-with-api-key","default_model":"gpt-4.1-mini"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['id'])")
```

Create a Groq provider connection:

```bash
GROQ_PROVIDER_ID=$(curl -s -X POST http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/llm-providers \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -d '{"name":"Groq","provider_type":"groq","api_key":"replace-with-api-key","default_model":"openai/gpt-oss-120b"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['id'])")
```

Test an LLM provider connection:

```bash
curl -s -X POST http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/llm-providers/$LLM_PROVIDER_ID/test \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Create a SQLite database connection:

```bash
DATABASE_CONNECTION_ID=$(curl -s -X POST http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/database-connections \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -d '{"name":"Local SQLite","provider_type":"sqlite","database_name":"/tmp/example.db"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['id'])")
```

Discover database schema and routines:

```bash
curl -s http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/database-connections/$DATABASE_CONNECTION_ID/schema \
  -H "Authorization: Bearer $ACCESS_TOKEN"

curl -s http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/database-connections/$DATABASE_CONNECTION_ID/routines \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

List workspace audit logs:

```bash
curl -s http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/audit-logs \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

## Migrations

Apply all migrations:

```bash
uv run alembic upgrade head
```

Check current migration heads:

```bash
uv run alembic heads
```

Generate static migration SQL:

```bash
uv run alembic upgrade head --sql
```

## Development Commands

```bash
uv run pytest
uv run ruff check .
uv run mypy src tests
uv run sql-assistant-evaluate-memory --top-k 5
npm --prefix frontend run build
npm --prefix frontend test
```

Manual frontend smoke coverage is documented in
`docs/frontend_smoke_test.md`.

## Local Troubleshooting

If Docker hangs or the Postgres container stops responding, restart Docker
Desktop first. If local data can be discarded, reset the local database:

```bash
docker rm -f sql-assistant-postgres
docker volume rm sql-assistant_postgres_data
docker compose up -d postgres
uv run alembic upgrade head
```

If port `5432` is already used locally, keep the compose mapping on host port
`5433` and make sure `DATABASE_URL` uses `localhost:5433`.

If JWT logs show `InsecureKeyLengthWarning`, replace `JWT_SECRET_KEY` in `.env`
with a longer generated value:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

If `npm --prefix frontend test` fails with a Vite `.vite-temp` permission error
inside Codex, rerun it from a normal terminal or outside the sandbox.

## Dependency Policy

Dependencies are managed with `uv`.

- `pyproject.toml` defines direct runtime and development dependencies.
- `uv.lock` is the canonical lock file for exact, reproducible installs.
- `requirements.txt` is exported from `uv.lock` for pinned runtime installs.
- `requirements-dev.txt` is exported from `uv.lock` for pinned development installs.

Do not edit `requirements*.txt` by hand. Add or remove packages with `uv`, then
regenerate the exported requirements files.

Add runtime dependency:

```bash
uv add package-name
```

Add development dependency:

```bash
uv add --dev package-name
```

Regenerate pinned requirements files:

```bash
uv export --format requirements.txt --no-dev --no-emit-project --no-hashes --output-file requirements.txt
uv export --format requirements.txt --all-groups --no-emit-project --no-hashes --output-file requirements-dev.txt
```

Install exactly from the lock file:

```bash
uv sync --locked
```

Install exactly from exported requirements, when a requirements-based workflow is
needed:

```bash
uv pip sync requirements-dev.txt
```
