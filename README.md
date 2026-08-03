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

## Contents

- [Overview](#overview)
- [Highlights](#highlights)
- [How it works](#how-it-works)
- [Architecture](#architecture)
- [Tech stack](#tech-stack)
- [Getting started](#getting-started) — **install in ~5 minutes**
- [Configuration](#configuration)
- [API reference](#api-reference)
- [CLI & operations](#cli--operations)
- [Evaluation benchmark](#evaluation-benchmark)
- [Development](#development)
- [Security & deployment](#security--deployment-notes)
- [Roadmap](#roadmap) · [Contributing](#contributing) · [License](#license)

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
- 📐 **Built-in text-to-SQL benchmark** — grade generated SQL by its **execution result** against
  bundled northwind/pagila datasets (150 cases each), with per-case proof reports, model-vs-gold
  **efficiency** (plan cost / time / memory) and a multi-model comparison — see
  [Evaluation benchmark](#evaluation-benchmark).
- 👥 **Workspaces, roles & invitations** — owner / admin / member roles, hashed-token invitations, and
  workspace-scoped audit logs.
- 🗂️ **Multi-schema databases** — discovery walks every non-system schema, so a database like
  AdventureWorks (68 tables across `sales`/`person`/`production`/`humanresources`/`purchasing`) is
  fully visible. Tables outside the connection's default schema are addressed as `schema.table` end to
  end — prompt context, generated SQL, safety checks, policy rules, and the ER diagram — while
  single-schema databases stay completely unqualified (and keep their existing `schema_hash`).
- 🛡️ **Per-connection data access policies** — owners/admins attach deny-table / deny-column rules to a
  database connection; member queries that touch a denied table or column (or that can't be fully
  resolved against the schema) are blocked fail-closed before execution, while owners/admins bypass.
  A rule may be written bare (`customer` — denies that table in *every* schema) or qualified
  (`sales.customer` — denies only that schema's table).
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

## Getting started

Local setup takes ~5 minutes. Every command below is run from the repository root.

### Prerequisites

| Tool | Version | Used for |
|---|---|---|
| [Python](https://www.python.org/) + [`uv`](https://docs.astral.sh/uv/) | 3.12 | Backend & CLI |
| [Docker](https://www.docker.com/) (with Compose) | any recent | Local PostgreSQL + pgvector |
| [Node.js](https://nodejs.org/) | 18+ | Frontend (Vite) |
| An **LLM provider API key** | — | Generating SQL (OpenAI / Anthropic / Google / Groq / any OpenAI-compatible endpoint). Added later in the UI, not in `.env`. |

> An embedding endpoint (e.g. local [LM Studio](https://lmstudio.ai/) or Ollama) is **optional** — it
> only powers query-memory retrieval. Everything else works without it.

### 1 · Clone & install

```bash
git clone https://github.com/aliozerr/sql-assistant.git
cd sql-assistant
uv sync --locked            # creates .venv and installs the backend
```

### 2 · Configure environment

```bash
cp .env.example .env
```

Then set the two secrets in `.env` (the defaults are placeholders the app refuses to run with outside
local). Generate strong values:

```bash
python -c "import secrets; print('JWT_SECRET_KEY=' + secrets.token_urlsafe(48))"
python -c "import secrets; print('FERNET_KEY='     + secrets.token_urlsafe(48))"
```

Paste each line into `.env`. The default `DATABASE_URL` already points at the Docker Postgres below;
leave the rest as-is for local development.

### 3 · Start the database

```bash
docker compose up -d              # PostgreSQL 17 + pgvector, published on host port 5433
uv run alembic upgrade head       # create the schema
```

The image ships pgvector, so the vector extension migration just works. Port **5433** is used so it
won't clash with a Postgres you may already run on 5432.

### 4 · Run the app (two terminals)

```bash
# terminal 1 — backend API on http://127.0.0.1:8000
uv run sql-assistant

# terminal 2 — frontend UI on http://127.0.0.1:5173
cd frontend && npm install && npm run dev
```

### 5 · First use

Open **http://127.0.0.1:5173** and:

1. **Register** — in local mode the email verification code is returned inline (shown by the app /
   visible in the `/auth/register` response), so no SMTP is needed.
2. **Create a workspace.**
3. **Connect an LLM provider** (your API key) and a **database** (your own DB, or try the bundled
   SQLite sample at `docs/northwind.db`) in the **Connections** tab.
4. **Ask a question** in the Chat tab — you get a grounded answer, a chart, and the full read-only SQL
   trace.

A scripted `curl` walkthrough of the same flow lives in
[`docs/backend_smoke_test.md`](docs/backend_smoke_test.md).

### Troubleshooting

- **Backend won't start / DB errors** — confirm the container is healthy: `docker compose ps`
  (status should be `healthy`), then re-run `uv run alembic upgrade head`.
- **Port 5433 already in use** — change the host port in `docker-compose.yml` and the port in
  `DATABASE_URL` to match.
- **`.env` changes not taking effect** — settings are read once at startup; restart `uv run
  sql-assistant` after editing `.env`.
- **No verification email** — expected in local mode; use the inline code from the register response.

## Configuration

All settings are environment variables. Copy [`.env.example`](.env.example) and edit it — every value
there is a working local default **except the two secrets you must set yourself**. LLM provider and
database credentials are **not** in `.env`; you add those in the app's Connections tab (encrypted at
rest). The deeper LLM/pipeline tuning knobs are documented in the sub-sections after this reference.

### Environment variables

**You must set these** (the app refuses to start with the placeholder values outside local):

| Variable | Example | What it is |
|---|---|---|
| `JWT_SECRET_KEY` | `9f3c…` (≥32 chars) | Signs access tokens. Generate: `python -c "import secrets;print(secrets.token_urlsafe(48))"` |
| `FERNET_KEY` | `a1b2…` (any strong string) | Encrypts stored provider/DB credentials (a real key is derived from it via SHA-256). Generate the same way. Rotating it later: keep the old value in `ADDITIONAL_FERNET_KEYS`. |

**App & server**

| Variable | Example / default | What it does |
|---|---|---|
| `APP_ENV` | `local` | `local` relaxes checks; any other value enables fail-closed production guards (real secrets, no localhost CORS, HSTS, …). |
| `API_HOST` / `API_PORT` | `127.0.0.1` / `8000` | Where the backend listens. |
| `RELOAD` | `true` | Auto-reload on code change (turn off in prod). |
| `ENABLE_DOCS` | `true` | Serve `/docs` and `/redoc` (turn off in prod). |
| `FRONTEND_BASE_URL` | `http://127.0.0.1:5173` | Used in invitation/verification links. |
| `CORS_ALLOWED_ORIGINS` | `["http://127.0.0.1:5173"]` | JSON array of allowed browser origins. In prod set your real frontend origin. |
| `CORS_ALLOWED_ORIGIN_REGEX` | `^http://(127\.0\.0\.1\|localhost):\d+$` | Convenience for any localhost port in dev; **clear it in prod**. |

**Platform database** (the app's own Postgres — not the databases users query)

| Variable | Example / default | What it does |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://postgres:postgres@localhost:5433/sql_assistant` | Connection string. Matches the Docker Compose Postgres out of the box. |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | `10` / `20` | Connection pool. Keep `replicas × (pool + overflow)` under Postgres `max_connections`. |
| `USER_DB_POOL_SIZE` / `USER_DB_MAX_OVERFLOW` / `USER_DB_ENGINE_CACHE_SIZE` | `5` / `5` / `32` | Pools for the **user** databases (many can be cached at once, so keep each small). |
| `SQLITE_DATA_DIRECTORY` | _(blank)_ | Confinement root for file-backed `sqlite` user connections; every SQLite path must resolve inside it (`:memory:` is always allowed). Blank is accepted only for local/development/test `APP_ENV` — any other environment rejects file-backed SQLite connections until it is set. |

**Auth & sessions**

| Variable | Example / default | What it does |
|---|---|---|
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | Access-token lifetime. |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `14` | Refresh-token (httpOnly cookie) lifetime. |
| `REFRESH_TOKEN_COOKIE_SAMESITE` | `lax` | `lax` for same-site/local; `none` (forces Secure) when frontend and API are on different sites. |

**Email / SMTP** — optional locally (the verification code is returned inline); required to actually
send verification codes and workspace invitations.

| Variable | Example | What it does |
|---|---|---|
| `EMAIL_FROM_ADDRESS` | `noreply@yourapp.com` | Sender address (leave blank to disable sending). |
| `SMTP_HOST` / `SMTP_PORT` | `smtp.gmail.com` / `587` | SMTP server. Gmail needs an **app password**, not your login password. |
| `SMTP_USERNAME` / `SMTP_PASSWORD` | `…` / `…` | SMTP credentials. |
| `SMTP_USE_TLS` | `true` | STARTTLS. |

**Embeddings & query memory** — optional; only powers retrieval of approved example queries. Leave the
defaults if you have no embedding endpoint (memory retrieval is simply empty).

| Variable | Example / default | What it does |
|---|---|---|
| `EMBEDDING_PROVIDER_TYPE` | `local_http` | `local_http` (LM Studio/Ollama-style) or `openai`. |
| `EMBEDDING_BASE_URL` | `http://127.0.0.1:1234/v1` | Embedding API endpoint. |
| `EMBEDDING_API_KEY` | `` | Key if the endpoint needs one (blank for local). |
| `EMBEDDING_MODEL` / `EMBEDDING_DIMENSIONS` | `text-embedding-bge-m3` / `1024` | Model and its vector size — `DIMENSIONS` must match the model (and the stored vectors). |

**Rate limiting** — `CHAT_RATE_LIMIT_REQUESTS` (default `30`) per `CHAT_RATE_LIMIT_WINDOW_SECONDS`
(`60`) per user on chat endpoints; set requests to `0` to disable.

The remaining variables tune the LLM pipeline itself (timeouts, answer step, judge, visualization,
determinism, retries) and are covered next.

### Performance & latency

The pipeline budget bounds the whole chat request; each stage takes the smaller of its own cap and the
remaining budget. Defaults are generous enough for remote models that respond in ~10–15s — lower them
when you standardize on fast providers.

| Variable | Default | Purpose |
|---|---|---|
| `QUERY_PIPELINE_TIMEOUT_SECONDS` | `90` | Total budget for one chat request (cloud providers) |
| `LOCAL_LLM_TIMEOUT_SECONDS` | `150` | Budget for `local` provider chat generation (pipeline + stage cap). Local models load and generate slower than cloud APIs, so they get their own generous, tunable budget; cloud providers are unaffected. Raise for large models on slow hardware. |
| `SQL_GENERATION_TIMEOUT_SECONDS` | `40` | Cap for the SQL-generation LLM call (cloud providers) |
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
| `LLM_PROVIDER_ALLOWED_HOSTS` | `[]` | Exact custom-provider hostnames allowed outside local/test. Production custom endpoints fail closed until listed. |
| `LLM_PROVIDER_ALLOW_PRIVATE_NETWORKS` | `false` | Permit an allowlisted private/loopback custom provider in production. Keep disabled unless the deployment intentionally reaches an internal model server. |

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

`FOLLOWUP_SUGGESTIONS_LLM_ENABLED` (default on) adds one small JSON call after each successful
answer to offer 2–3 clickable follow-up question chips in the chat; failures never block the
answer. Set it to `false` to skip the extra provider call (e.g. for benchmark runs).

`CLARIFICATION_ENABLED` (default on) lets the SQL generator return a single clarifying question
instead of SQL when a request is genuinely ambiguous; the pipeline stops before execution and the
user's next message resolves it. The bar is high (it prefers answering with a stated assumption when a
reasonable default exists) and a clarification is asked at most once per thread — never on the turn
right after one, so it cannot loop. Set it to `false` to always generate best-effort SQL.

### Product-improvement telemetry (workspace opt-out)

Each workspace carries an `improvement_telemetry_enabled` flag (default on, editable by the workspace
owner alongside the answer language). While it is on the assistant records a handful of privacy-safe
signals for later study — edited-SQL diff pairs, clarification outcome pairs, follow-up chip clicks,
chart→table overrides, execution-repair before/after pairs, and data-access-policy denial counts.

Every signal is metadata- or hash-level. Generated SQL text is retained for edit and repair pairs
because it is already persisted in chat message metadata today, but result rows are never captured
and question text lives only in fields that already store it elsewhere. Under KVKK/GDPR each workspace
owner can turn the flag off from workspace settings; the platform then records no further signals for
that workspace at all. Aggregate counts (last 30 days) are exposed to platform admins on the console
overview so they can see whether telemetry is arriving without ever accessing tenant data.

### Workspace LLM data sharing (default off)

Each workspace has three owner-controlled LLM data-sharing switches, all defaulting to `false`:

- **Schema sample values** permits sampled database cell values in schema prompts. Schema, table, and
  column metadata still reaches the SQL-generation model because it is required to write SQL.
- **Query result rows** permits bounded current result rows and prior-result context in answer, judge,
  and visualization model stages.
- **Query-memory embeddings** permits prior questions, approved SQL, and explanations to be sent to
  embedding providers and the selected LLM provider for retrieval and prompt context.

Members and admins can see the current settings and disclosures, but only the workspace owner can
change them.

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
uv run sql-assistant-prune-chat-history [--retention-days N] # delete inactive chats and result rows
uv run sql-assistant-cleanup-invitations                     # expire stale invitations
uv run sql-assistant-run-scheduled-reports                   # email due report digests (cron, every 15 min)
uv run sql-assistant-backfill-query-memory                   # backfill embeddings
uv run sql-assistant-recalculate-query-memory                # recompute memory health
uv run sql-assistant-evaluate-memory --top-k 5               # retrieval evaluation fixture
uv run sql-assistant-evaluate-judge                          # LLM-judge contract fixture
uv run sql-assistant-benchmark                               # text-to-SQL accuracy benchmark (stores a run)
uv run sql-assistant-benchmark-report                        # multi-model proof + efficiency report files
```

Migrations are managed with Alembic (`uv run alembic upgrade head`). Migration `0015_embedding_vectors`
runs `CREATE EXTENSION IF NOT EXISTS vector` — make sure the migration role can create extensions, or
have a DBA enable `pgvector` first.

## Evaluation benchmark

A built-in harness measures how well a connected model turns questions into SQL, graded by the
**executed result** (not string match) against a hand-written ground-truth query per case.

- **Datasets** — bundled [northwind](src/sql_assistant/evaluation/datasets/northwind_text2sql.json)
  (SQLite) and [pagila](src/sql_assistant/evaluation/datasets/pagila_text2sql.json) (PostgreSQL),
  **150 cases each** (50 easy / 50 medium / 50 hard), covering joins, CTEs, window functions,
  date logic and contrast pairs.
- **What it measures** — execution accuracy (overall, per difficulty, per SQL feature), latency, and —
  on PostgreSQL — **model-vs-gold efficiency** (`EXPLAIN (ANALYZE, BUFFERS)`: plan cost, time, I/O,
  peak memory) so you can see whether the generated SQL is as optimal as the reference.
- **Reports** — `sql-assistant-benchmark-report` runs one or more models and writes, per model, a
  Markdown proof report (gold vs. model SQL and results, failures first), a per-case CSV, a full JSONL
  trace, and a `.manifest.json` provenance file. It reports case and attempt accuracy (with a 95% CI),
  and rejects comparisons whose dataset, schema, prompt, memory, or generation manifests differ.
- **Memory mode** — `--memory-mode isolated` is the default for clean comparisons. Use
  `--memory-mode workspace` only when you intentionally want to measure workspace query-memory help.

```bash
SOURCE_REVISION=<commit-sha> uv run sql-assistant-benchmark-report \
  --workspace-id <WS> --database-connection-id <DB> \
  --llm-connection-id <MODEL_A> --llm-connection-id <MODEL_B> \
  --dataset pagila --repeats 1 --report-dir benchmark_reports
```

Set `SOURCE_REVISION` to the source commit SHA for every benchmark run; it is recorded in the manifest
and makes later comparisons reproducible.

Methodology and how to extend the datasets are in
[`docs/text2sql_evaluation.md`](docs/text2sql_evaluation.md); a worked report with charts is in
[`docs/benchmark_final_report_v2.md`](docs/benchmark_final_report_v2.md).

### Dataset quality gate (linter)

Every case in a dataset must be **provably answerable** against the pinned source database —
no questions about data that is not there, and no hand-waved difficulty labels. The
`sql-assistant-lint-dataset` CLI enforces this, and the
[golden Pagila set](src/sql_assistant/evaluation/datasets/pagila_golden_text2sql.json)
(30 cases) is the first dataset fully under the gate.

- **Static rules (deterministic, run in CI)** — the gold SQL parses via sqlglot for the
  dataset's dialect and passes the read-only validator; the **declared difficulty equals the
  tier computed from the SQL** (`easy` = single table, no join; `medium` = ≤2 joins and/or
  GROUP BY / HAVING / top-N / date functions; `hard` = ≥3 joins or subquery / CTE / window /
  set operation); `categories` only uses the allowed semantic set (`aggregation`,
  `time-series`, `top-n`, `ratio`, `negation`, `empty-result`, `clarification-expected`);
  and the dataset pins a `schema_hash`.
- **Execution rules (local only — CI provisions no database)** — the gold SQL executes and
  returns rows unless the case is marked `expects_empty`; WHERE literals are range-checked
  against the live min/max of their column (best-effort, reported as warnings); and the live
  database's structural schema hash must match the dataset's pinned `schema_hash`, so schema
  drift fails the lint instead of silently rotting the dataset.

```bash
# deterministic checks only (what CI runs)
uv run sql-assistant-lint-dataset --dataset pagila_golden

# full check against the pinned local Pagila database
uv run sql-assistant-lint-dataset --dataset pagila_golden \
  --database-url "postgresql+psycopg://<user>:<password>@localhost:5434/postgres"
```

The [`eval-dataset` workflow](.github/workflows/eval-dataset.yml) runs the static lint and the
evaluation unit tests on every PR touching `src/sql_assistant/evaluation/`. When you change the
target database's schema on purpose, re-pin: compute the new hash with
`sql_assistant.evaluation.dataset_lint.compute_live_schema_hash` and update the dataset's
`schema_hash`, then re-run the execution lint.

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
