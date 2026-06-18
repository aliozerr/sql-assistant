<div align="center">

# SQL Assistant

**Provider-agnostic, multi-tenant data assistant for safe natural-language analytics over your own databases.**

Ask questions in plain language. Get answers grounded in validated, read-only SQL — with full execution traces, reviewable query memory, and pluggable LLM providers.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL%20+%20pgvector-4169E1?logo=postgresql&logoColor=white)
![Type-checked: mypy](https://img.shields.io/badge/types-mypy%20strict-2A6DB2)
![Lint: ruff](https://img.shields.io/badge/lint-ruff-D7FF64)
![Tests: pytest](https://img.shields.io/badge/tests-pytest-0A9EDC)

</div>

---

## Overview

SQL Assistant lets a user sign in, create a workspace, connect their own LLM provider and database
credentials, and ask analytical questions in workspace-scoped chat sessions.

For each question the backend builds schema context, retrieves approved example queries, generates a
**read-only** SQL statement, validates it, executes it under strict bounds, and returns a grounded
answer with a full trace. Successful runs become **query-memory candidates** that human reviewers can
approve, so the system gets more consistent over time without auto-executing anything it learned.

The product is designed around **tenant isolation, secret handling, auditability, and conservative
human approval** before learned examples are reused.

> **Why "provider-agnostic"?** You bring the model. OpenAI, Anthropic, Google, Groq, and any
> OpenAI-compatible endpoint (OpenRouter, local LM Studio/Ollama, …) all work through the same safety
> contract — the pipeline normalizes their quirks so behavior stays comparable across models.

## Highlights

- 🔒 **Read-only by design** — every generated query passes a dialect-aware validator that blocks
  writes, DDL, transaction control, stored-routine execution, and multi-statement SQL before anything
  touches your database.
- 🧠 **Adaptive schema context** — full schema for small databases; compact catalog + deterministic
  table selection (with optional LLM assist) for large ones; one bounded retry when a query references
  something it shouldn't.
- 🗂️ **Reviewable query memory** — successful answers become candidates; reviewers approve/reject them;
  approved examples are retrieved via pgvector and injected as few-shot guidance.
- ⚡ **Fast, deterministic pipeline** — deterministic answer synthesis and chart selection by default
  (no wasted LLM round-trips), with `seed`/`top_p` for reproducible generation.
- 📊 **Safe visualization** — results are profiled deterministically and rendered as validated chart
  specs (bar / line / metric / pie / donut / histogram / table). The model never emits executable UI code.
- 📤 **Saved reports, dashboards & scheduled digests** — save an answered question (SQL + chart) as a
  re-runnable report, export any result to CSV, group reports into a live multi-chart **dashboard**, and
  email **scheduled digests** (daily / weekly / monthly, 15-minute resolution) with the full result
  attached as CSV — delivered by a cron-driven runner, never by the web process.
- 🧪 **Quality signals** — deterministic safety + quality checks, optional non-blocking LLM judge, and
  user feedback feed the memory review queue.
- 👥 **Workspaces, roles & invitations** — owner / admin / member roles, hashed-token invitations, and
  workspace-scoped audit logs.
- 📈 **Observability** — per-operation latency (p50/p95), token usage, and operation status, scoped per
  workspace.

## How it works

```text
                ┌─────────────────────────────────────────────────────────────┐
  user question │  schema context  +  approved memory  +  recent conversation  │
       ─────────►                                                              │
                └───────────────────────────────┬─────────────────────────────┘
                                                 ▼
                                  ┌───────────────────────────┐
                                  │  SQL generation (LLM)      │  ← seed / top_p, JSON contract
                                  └───────────────┬───────────┘
                                                  ▼
                                  ┌───────────────────────────┐
                                  │  Read-only validation      │  ← blocks writes/DDL/side effects
                                  └───────────────┬───────────┘
                                                  ▼
                                  ┌───────────────────────────┐
                                  │  Bounded execution         │  ← row limit + statement timeout
                                  └───────────────┬───────────┘
                                                  ▼
            ┌──────────────────────┬──────────────┴──────────────┬─────────────────────┐
            ▼                      ▼                              ▼                     ▼
   deterministic answer   deterministic chart spec     deterministic quality   optional LLM judge
   (or optional LLM)       (validated, safe)            + safety signals        (non-blocking)
            └──────────────────────┴──────────────┬──────────────┴─────────────────────┘
                                                  ▼
                                 answer + chart + full SQL trace
                                                  │
                                                  ▼
                                  query-memory candidate → human review → approved example
```

## Architecture

**Workspace is the tenant boundary.** Provider keys, database connections, chat sessions, feedback,
query memory, embeddings, invitations, and audit events are all scoped to a workspace. Owners/admins
manage credentials; members use existing workspace connections in chat but cannot create, edit, or test
them.

Two database categories are always kept separate:

| | **Internal platform DB** | **User-connected DBs** |
|---|---|---|
| Owner | This application | Your workspace users |
| Engine | PostgreSQL + pgvector | PostgreSQL · MySQL · SQLite · SQL Server-style |
| Stores | users, workspaces, tokens, chat, feedback, audit, connection metadata, schema/routine snapshots, query memory, embeddings | your business data, queried only through the read-only pipeline |

Generated-SQL validation and bounded execution live in the platform service layer, so the REST API,
the frontend, and any future integration reuse the **same safety contract**.

## Tech stack

**Backend** — Python 3.12 · FastAPI · Pydantic · SQLAlchemy · Alembic · PostgreSQL + pgvector · sqlglot
· `uv` · `pytest` / `ruff` / `mypy` (strict)

**Frontend** — React 19 · TypeScript · Vite · Vitest · Recharts · lucide-react

## Quick start

### Prerequisites

- Python 3.12 and [`uv`](https://docs.astral.sh/uv/)
- Docker (for local PostgreSQL + pgvector)
- Node.js (for the frontend)
- An LLM provider API key, and an embedding endpoint (e.g. local LM Studio) for query memory

### 1 · Install & configure

```bash
uv sync --locked
cp .env.example .env

# generate strong local secrets and paste them into .env
python -c "import secrets; print('JWT_SECRET_KEY=' + secrets.token_urlsafe(48))"
python -c "from cryptography.fernet import Fernet; print('FERNET_KEY=' + Fernet.generate_key().decode())"
```

### 2 · Start PostgreSQL & run migrations

```bash
docker compose up -d postgres      # published on host port 5433 to avoid clashing with a local Postgres
uv run alembic upgrade head
```

### 3 · Run the backend & frontend

```bash
uv run sql-assistant                                              # API on http://127.0.0.1:8000
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173     # UI  on http://127.0.0.1:5173
```

Register a user, verify the email code (returned inline in local/test environments), create a
workspace, connect a provider and a database, and start asking questions. A full `curl` walkthrough
lives in [`docs/backend_smoke_test.md`](docs/backend_smoke_test.md).

## Configuration

All settings are environment variables (see [`.env.example`](.env.example) for the complete list).
The most impactful knobs:

### Performance & latency

The pipeline budget bounds the whole chat request; each stage takes the smaller of its own cap and the
remaining budget. Defaults are generous enough for remote models that respond in ~10–15s — lower them
when you standardize on fast providers.

| Variable | Default | Purpose |
|---|---|---|
| `QUERY_PIPELINE_TIMEOUT_SECONDS` | `90` | Total budget for one chat request |
| `SQL_GENERATION_TIMEOUT_SECONDS` | `40` | Cap for the SQL-generation LLM call |
| `ANSWER_SYNTHESIS_TIMEOUT_SECONDS` | `35` | Cap for the answer step (when LLM answers are enabled) |
| `QUERY_EXECUTION_TIMEOUT_SECONDS` | `15` | Statement timeout on the user database |
| `SQL_GENERATION_MAX_TOKENS` | `3000` | Token budget (headroom for reasoning models) |

### Answer step (speed vs. prose)

| Variable | Default | Purpose |
|---|---|---|
| `ANSWER_SYNTHESIS_LLM_ENABLED` | `false` | `false` = fast deterministic answer (no second LLM call). `true` = dedicated natural-language answer |
| `ANSWER_SYNTHESIS_REASONING_EFFORT` | _(blank)_ | When LLM answers are on, send e.g. `low` to keep reasoning models fast. Leave blank if your provider rejects `reasoning_effort` |

### Cross-model consistency

| Variable | Default | Purpose |
|---|---|---|
| `LLM_REQUEST_SEED` | `7` | Reproducible generation for providers that honor `seed` |
| `LLM_REQUEST_TOP_P` | `1.0` | Sampling nucleus (with `temperature=0`) |
| `OPENAI_COMPATIBLE_JSON_MODE_ENABLED` | `false` | Send `response_format=json` to OpenAI-compatible providers (some reject it) |

### Embeddings & retrieval (query memory)

```env
EMBEDDING_PROVIDER_TYPE=local_http
EMBEDDING_BASE_URL=http://127.0.0.1:1234/v1
EMBEDDING_MODEL=text-embedding-bge-m3
EMBEDDING_DIMENSIONS=1024
QUERY_MEMORY_TOP_K=5
QUERY_MEMORY_MIN_SIMILARITY=0.70
QUERY_MEMORY_STRONG_SIMILARITY=0.90
```

Embeddings are platform-managed — ordinary users connect providers and databases but never configure a
separate embedding endpoint. Embeddings are stored as JSON (for portability) and in a `pgvector` column
(for database-side nearest-neighbor search); retrieval falls back to the JSON path and records the
reason if pgvector is unavailable.

### Visualization & LLM judge

`VISUALIZATION_PLANNER_ENABLED`, `VISUALIZATION_PLANNER_LLM_ENABLED`, `LLM_JUDGE_ENABLED`
(default off) and related token/timeout caps are documented in `.env.example`. The deterministic
profiler selects charts without an LLM call; the LLM planner and judge are optional add-ons.

## API reference

<details>
<summary><strong>Auth & workspaces</strong></summary>

```text
POST /auth/register · POST /auth/verify-email · POST /auth/verify-email/resend
POST /auth/login · POST /auth/refresh · POST /auth/logout · GET /auth/me

POST /workspaces · GET /workspaces · DELETE /workspaces/{id}

POST   /workspaces/{id}/invitations · GET /workspaces/{id}/invitations
DELETE /workspaces/{id}/invitations/{invitation_id}
GET    /workspace-invitations/{token} · POST /workspace-invitations/{token}/accept
```
</details>

<details>
<summary><strong>Connections & metadata</strong></summary>

```text
GET  /capabilities/providers

POST /workspaces/{id}/llm-providers · GET/PATCH/DELETE …/{llm_provider_connection_id}
POST …/{llm_provider_connection_id}/test

POST /workspaces/{id}/database-connections · GET/PATCH/DELETE …/{database_connection_id}
POST …/{database_connection_id}/test
GET  …/{database_connection_id}/schema · GET …/{database_connection_id}/routines
```
</details>

<details>
<summary><strong>Chat, feedback & query memory</strong></summary>

```text
POST/GET/DELETE /workspaces/{id}/sessions[/{session_id}]
GET/POST/DELETE /workspaces/{id}/sessions/{session_id}/messages
POST            /workspaces/{id}/sessions/{session_id}/ask
GET/PUT         /workspaces/{id}/sessions/{session_id}/messages/{message_id}/feedback

GET   /workspaces/{id}/query-memory/candidates       # filters: status, review_filter, database_connection_id
PATCH /workspaces/{id}/query-memory/candidates/{candidate_id}
POST  /workspaces/{id}/query-memory/embeddings/backfill

GET   /workspaces/{id}/audit-logs · GET /workspaces/{id}/metrics/summary
GET   /health
```
</details>

<details>
<summary><strong>Saved reports, schedules & dashboards</strong></summary>

```text
GET/POST     /workspaces/{id}/saved-reports · DELETE …/{saved_report_id}
POST         /workspaces/{id}/saved-reports/{saved_report_id}/run

GET/POST     /workspaces/{id}/report-schedules · PATCH/DELETE …/{schedule_id}

GET/POST     /workspaces/{id}/dashboards · PATCH/DELETE …/{dashboard_id}
```
</details>

## CLI & operations

```bash
uv run sql-assistant-prune-audit-logs [--retention-days N]   # audit retention
uv run sql-assistant-cleanup-invitations                     # expire stale invitations
uv run sql-assistant-run-scheduled-reports                   # email due report digests (cron, every 15 min)
uv run sql-assistant-backfill-query-memory                   # backfill embeddings
uv run sql-assistant-recalculate-query-memory                # recompute memory health
uv run sql-assistant-evaluate-memory --top-k 5               # retrieval evaluation fixture
uv run sql-assistant-evaluate-judge                          # LLM-judge contract fixture
uv run sql-assistant-benchmark                               # cross-database benchmark
```

The **text-to-SQL accuracy harness** grades generated SQL by its **execution
result** (not string match) against a bundled dataset — `--dataset northwind`
(SQLite, 90 cases) or `--dataset pagila` (PostgreSQL, 120 cases). Run it with
`python -m sql_assistant.evaluation.text2sql_benchmark …`; full instructions are
in [`docs/text2sql_evaluation.md`](docs/text2sql_evaluation.md).

Migrations are managed with Alembic (`uv run alembic upgrade head`). Migration `0015_embedding_vectors`
runs `CREATE EXTENSION IF NOT EXISTS vector` — make sure the migration role can create extensions, or
have a DBA enable `pgvector` first.

## Development

```bash
uv run pytest                      # backend tests
uv run ruff check .                # lint
uv run mypy src tests              # strict type-check
npm --prefix frontend run build    # frontend build + typecheck
npm --prefix frontend test         # frontend tests
```

Dependencies are managed with `uv` (`pyproject.toml` + `uv.lock`); `requirements*.txt` are **exported**
from the lock file — never edit them by hand. Manual frontend smoke coverage is in
[`docs/frontend_smoke_test.md`](docs/frontend_smoke_test.md).

## Security & deployment notes

- **Read-only contract.** SQL is validated before execution; PostgreSQL and MySQL apply statement-level
  timeouts, and SQLite keeps lock/busy-timeout protection.
- **Secrets stay out of git.** Provider/database credentials are Fernet-encrypted at rest; `.env` is
  git-ignored. Never commit real keys.
- **Fail-closed in production.** With `APP_ENV` set to a non-local value, the backend refuses to start
  if placeholder secrets, hot reload, built-in docs, a localhost `FRONTEND_BASE_URL`, or **localhost/
  wildcard CORS** remain enabled. At startup it also verifies the database is reachable and the Fernet
  keychain round-trips, so a misconfigured process fails fast instead of 500-ing on the first request:

  ```env
  APP_ENV=production
  RELOAD=false
  ENABLE_DOCS=false
  JWT_SECRET_KEY=<strong-generated-secret>
  FERNET_KEY=<strong-generated-secret>
  FRONTEND_BASE_URL=https://your-app.example.com
  # CORS must name the real frontend origin(s); the localhost default is rejected in prod.
  CORS_ALLOWED_ORIGINS=["https://your-app.example.com"]
  CORS_ALLOWED_ORIGIN_REGEX=
  # If the frontend and API are on different sites, the refresh cookie must be cross-site:
  REFRESH_TOKEN_COOKIE_SAMESITE=none
  ```

- **Security headers & CSP.** The API sends `X-Content-Type-Options`, `X-Frame-Options`,
  `Referrer-Policy`, a strict `Content-Security-Policy`, and (outside local) HSTS on every response;
  the production frontend bundle ships a `script-src 'self'` CSP meta tag. State-changing cookie routes
  (`/auth/refresh`, `/auth/logout`) reject untrusted request `Origin`s (CSRF defense).
- **Rate limiting & pooling.** The LLM-backed chat endpoints enforce a per-user request rate
  (`CHAT_RATE_LIMIT_REQUESTS`), and both the platform and user databases are connection-pooled. The
  rate limiter is **in-process** (per replica) — move it to Redis before scaling beyond one backend,
  and keep `replicas × (DB_POOL_SIZE + DB_MAX_OVERFLOW)` under the database's `max_connections`.

## Roadmap

Detailed plans live in [`docs/remaining_phase_roadmap.md`](docs/remaining_phase_roadmap.md).

- ✅ Read-only query pipeline, schema context, answer synthesis & trace
- ✅ Query memory, embedding retrieval, review queue & health signals
- ✅ Deterministic quality + optional LLM judge, user feedback
- ✅ Workspaces, roles, invitations, audit logs & retention
- ✅ LLM-guided visualization with validated chart specs
- ✅ Per-operation latency, token & status metrics
- ✅ Production hardening — fail-closed config, security headers/CSP, CSRF defense, per-user rate
  limiting, connection pooling, startup health checks
- ✅ Saved reports, multi-report dashboards, CSV export & cron-driven scheduled email digests
- 🔜 Cross-database golden-result benchmarks (memory uplift, chart reliability)
- 🔜 Horizontal-scale work — async request pipeline and a Redis-backed rate limiter
- 🔜 A deployment kit (containers, backups, monitoring runbook)
- 💤 MCP adapter (deferred until external agent access is an explicit goal)

## Not implemented yet

Google OAuth · automatic memory approval · direct SQL reuse from approved memory · blocking judge gates
· MCP server wrappers.

## Contributing

Contributions are welcome. Please keep changes small and reviewable, work on a focused
`feature/…` / `fix/…` branch (not `main`), add or update tests for new behavior, and run the full
check suite (`pytest`, `ruff`, `mypy`, frontend build/test) before opening a PR. See
[`AGENTS.md`](AGENTS.md) for collaboration conventions.

## License

No license has been chosen yet. Until a `LICENSE` file is added, all rights are reserved by the author;
open an issue if you'd like to use this project.
