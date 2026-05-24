# SQL Assistant

Provider-agnostic LLM data assistant platform.

SQL Assistant is a secure, multi-tenant backend for a data assistant product. A
user signs in, creates or selects a workspace, connects provider/database
configuration under that workspace, and starts workspace-scoped chat sessions.
The long-term query engine will use SQL validation plus Vanna-style query memory
so successful question-SQL examples can be reused safely.

## What Exists Today

- Password authentication with JWT access tokens and hashed refresh tokens.
- User registration, login, token refresh, logout, and current-user lookup.
- Workspace creation and listing.
- Workspace role foundation with owner/admin/member role hierarchy.
- Workspace-scoped chat session creation, listing, and lookup.
- Internal audit log model and service, with audit events written for auth,
  workspace creation, and chat session creation.
- PostgreSQL-based internal platform database with Alembic migrations.
- Local Docker Compose setup for PostgreSQL with pgvector support.

Google OAuth, LLM provider connections, external database connections, query
memory, SQL generation, and frontend screens are intentionally not implemented
yet.

## Architecture

There are two different database concepts:

- Internal platform database: PostgreSQL owned by this application. It stores
  users, workspaces, refresh tokens, chat sessions, audit logs, and future
  provider/database connection metadata.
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

## API Overview

Health:

```text
GET /health
```

Authentication:

```text
POST /auth/register
POST /auth/login
POST /auth/refresh
POST /auth/logout
GET  /auth/me
```

Workspaces:

```text
POST /workspaces
GET  /workspaces
```

Chat sessions:

```text
POST /workspaces/{workspace_id}/sessions
GET  /workspaces/{workspace_id}/sessions
GET  /workspaces/{workspace_id}/sessions/{chat_session_id}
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
  -d '{"email":"test@example.com","password":"correct-password","full_name":"Test User"}'
```

Capture an access token:

```bash
ACCESS_TOKEN=$(curl -s -X POST http://127.0.0.1:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"test@example.com","password":"correct-password"}' \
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
```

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
