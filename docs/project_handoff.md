# Project Handoff

This document is the short, practical handoff for continuing SQL Assistant in a
fresh Codex/OpenAI conversation. Start by reading this file, then read
`README.md`, `AGENTS.md`, and `docs/frontend_backlog.md`.

## How To Use This Document

- Treat this as the current project map, not a permanent changelog.
- When a listed open item is completed, update or remove that item so only the
  remaining work stays visible.
- Keep changes small and commit each meaningful slice separately.
- Follow `AGENTS.md`: explain before editing, add tests for new behavior, use
  explicit return types/docstrings, use `uv`, and do not push unless asked.
- Never commit `.env`, real SMTP credentials, provider API keys, or database
  passwords.

## Product Goal

SQL Assistant is a provider-agnostic, database-agnostic data assistant platform.
Users register/login, create workspaces, connect their own LLM provider and
database, then ask questions in workspace-scoped chat sessions.

The current query engine is Vanna-style, with manual approval as the safety
boundary for reusable memory:

1. Search prior approved memories with available embeddings.
2. Use high-confidence matches as examples, not direct executable SQL.
3. Ask the LLM to generate fresh SQL with schema, memory, and recent-chat context.
4. Validate SQL before execution.
5. Execute only against the selected workspace database connection.
6. Return answer text, query metadata, and later visualization payloads.
7. Store useful question-SQL-metadata examples as candidate memory, then promote
   to approved memory through validation/review rules.

## Current Branch State

- Current active work is retrieval hardening after the Phase 4 merge.
- Phase 4 delivered schema/routine snapshots, approved-memory retrieval
  metadata, bounded conversation context, deterministic safety metadata, and
  frontend trace visibility.

Before continuing on a new machine/session:

```bash
git status --short
git log --oneline -10
```

If this branch has been pushed/merged elsewhere, pull latest before starting a
new task and create a fresh focused branch.

## What Exists Now

Backend:

- FastAPI app with health endpoint.
- Password auth with JWT access tokens and hashed refresh tokens.
- Register, login, refresh, logout, and current-user endpoints.
- Password policy: minimum 8 chars, uppercase, number, special character.
- Email verification code storage with SHA-256 hashes.
- Email verification and resend endpoints.
- SMTP delivery for verification codes.
- Local/test fallback can expose the code in the response; production-like
  environments require SMTP configuration.
- Users, workspaces, workspace memberships, chat sessions, audit logs, LLM
  provider connections, and database connections.
- Workspace roles: owner/admin/member.
- Workspace creation/list/delete.
- Workspace slug uniqueness is scoped to the current user's workspaces, not
  global across all users.
- Workspace-scoped chat session create/list/get/delete.
- LLM provider connection create/list/delete/test.
- Database connection create/list/delete/test.
- Database schema and stored routine discovery endpoints.
- Provider capabilities endpoint for frontend forms.
- Audit log endpoint and formatted frontend audit display.
- Alembic migrations through `0014_query_memory_embeddings`.

Frontend:

- Vite/React/TypeScript frontend under `frontend/`.
- Auth screen with sign in/create account modes.
- Password requirement checklist.
- Remember-me behavior for persisted login.
- Email verification screen with resend support.
- Dashboard shell with sidebar sections:
  - Overview
  - Connections
  - Metadata
  - Audit logs
  - Chat
- Workspace create/select/delete UI.
- Workspace list is scrollable and does not force the right-side panel to grow.
- LLM provider forms, including Groq and OpenAI-compatible support.
- Managed providers hide base URL when not configurable.
- Database provider forms for PostgreSQL, MySQL, SQLite, and MSSQL-ready shape.
- Connection test buttons after saved connections.
- Metadata discovery UI.
- Audit log UI displays structured fields instead of raw JSON.
- Chat session create/select/delete UI shell.
- Frontend code split foundation:
  - `frontend/src/AuthScreen.tsx`
  - `frontend/src/dashboardConfig.ts`
  - `frontend/src/AuditLogList.tsx`
  - `frontend/src/ConnectionList.tsx`
  - `frontend/src/MetadataPanels.tsx`
  - `frontend/src/ChatSessionShell.tsx`
  - `frontend/src/App.tsx` still owns dashboard state and handlers.

Docs:

- `README.md` documents current backend/frontend setup, SMTP/Gmail, Groq,
  tests, and local troubleshooting.
- `docs/frontend_backlog.md` tracks remaining frontend work by dependency.
- `docs/frontend_smoke_test.md` contains the manual frontend smoke checklist.
- `docs/backend_smoke_test.md` contains backend smoke commands.
- `docs/vanna_style_platform_plan.pdf` and `.tex` contain the broader platform
  plan created earlier.

## Local Setup Snapshot

Install dependencies:

```bash
uv sync --locked
```

Start internal Postgres:

```bash
docker compose up -d postgres
```

Run migrations:

```bash
uv run alembic upgrade head
```

Run backend:

```bash
uv run sql-assistant
```

Run frontend:

```bash
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5174
```

Run checks commonly used in this branch:

```bash
uv run pytest
npm --prefix frontend run build
npm --prefix frontend test
```

If `npm --prefix frontend test` fails with a Vite `.vite-temp` permission error,
rerun it outside the sandbox or from the user's normal terminal.

## Environment Notes

`.env` is local-only and must not be committed.

Important values:

```env
DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5433/sql_assistant
JWT_SECRET_KEY=<at-least-32-byte-secret>
FERNET_KEY=<local-fernet-key>
EMAIL_FROM_ADDRESS=<sender-email>
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=<smtp-user>
SMTP_PASSWORD=<smtp-app-password>
SMTP_USE_TLS=true
```

For Gmail SMTP, use a Google App Password, not the normal Google account
password.

If Docker hangs or Postgres connections fail, the local recovery path that
worked was:

```bash
docker rm -f sql-assistant-postgres
docker volume rm sql-assistant_postgres_data
docker compose up -d postgres
uv run alembic upgrade head
```

This deletes local platform data.

## Recently Verified Runtime Flow

The following flow was manually verified locally:

1. Reset Docker Postgres volume and reran migrations through the latest
   migration head.
2. Started backend with `uv run sql-assistant`.
3. Registered a new account.
4. Received the verification email through Gmail SMTP.
5. Verified email through `/auth/verify-email`.
6. Loaded dashboard data.
7. Created a workspace.
8. Created a chat session.

Backend logs showed `201 Created` for register, `200 OK` for verify-email, and
successful workspace/session calls.

## Known Issues And Decisions

- Google OAuth is intentionally postponed; normal email/password auth is enough
  for now.
- Login is currently allowed even when `email_verified_at` is null, but the
  frontend routes users through verification after registration. Decide later
  whether backend login should block unverified users.
- The chat page is a shell. Real message persistence, assistant responses, SQL
  generation, execution, and result rendering are not implemented yet.
- The dashboard uses hash-based sections. Full URL routing can wait until the
  app has more deep-linkable pages.

## Open Work Before Phase 3

No blocking frontend foundation items remain before moving into the
chat/message and query pipeline. Before merging the frontend foundation PR, run
the manual smoke checklist in `docs/frontend_smoke_test.md`.

Latest automated checks:

- `uv run pytest`: `179 passed`
- `npm --prefix frontend run build`: passed
- `npm --prefix frontend test`: `34 passed`
- `uv run alembic upgrade head`: passed

## Phase 3 Work To Start After Frontend Cleanup

The next product phase should focus on the real chat/query foundation:

Use `docs/phase_3_preparation.md` as the working implementation checklist for
Phase 3. The first PR should stay focused on chat message persistence before
LLM calls, SQL validation, SQL execution, or query memory are introduced.

1. Chat message persistence.
   - Message model and migrations.
   - Workspace/session/user scoping.
   - API endpoints for listing and creating messages.

2. SQL generation pipeline skeleton.
   - Request contract: workspace, session, question, selected LLM provider,
     selected DB connection.
   - Prompt loading from `src/sql_assistant/prompts`.
   - LLM provider abstraction usage.
   - SQL validator integration.

3. Query memory foundation.
   - Candidate and approved memory models.
   - Similarity search thresholds.
   - Store question, SQL, metadata, and execution summary.
   - Promote candidate to approved only after validation/review rules.

4. SQL execution guardrails.
   - Read-only SQL validation first.
   - Statement timeout and row limits.
   - Provider-specific database execution behavior.
   - Audit logs for generated SQL, executed SQL, and errors.

5. Frontend chat integration.
   - Message input and message list.
   - Loading and error states.
   - Show generated SQL/result metadata once backend contracts are stable.

## Later Work

- Visualization result contract and chart/table UI.
- Admin pages for platform-level user/workspace/provider oversight.
- Full URL routing instead of hash tabs.
- OAuth with Google.
- Production deployment plan for AWS/GCP/VPS.
- Stronger secret management for provider/database credentials.

## Useful Commands

Backend focused tests:

```bash
uv run pytest tests/test_auth_routes.py tests/test_workspace_routes.py
uv run pytest tests/test_platform_service.py tests/test_platform_models.py
```

Frontend checks:

```bash
npm --prefix frontend run build
npm --prefix frontend test
```

Migration:

```bash
uv run alembic upgrade head
```

Git status and recent commits:

```bash
git status --short
git log --oneline -10
```
