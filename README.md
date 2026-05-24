
# SQL Assistant

Provider-agnostic LLM data assistant platform.

The goal is to build a secure, multi-tenant data assistant where users can connect
their own database and LLM provider, ask questions in natural language, and reuse
approved question-SQL examples through a Vanna-style query memory layer.

## Initial Stack

- Backend: Python 3.12, FastAPI, Pydantic, SQLAlchemy, Alembic
- Package manager: `uv`
- Internal database: PostgreSQL with `pgvector`
- SQL validation: `sqlglot` plus connector-level read-only execution
- Future frontend: Next.js + TypeScript
- Future deployment: Docker Compose first, then VPS/AWS/GCP

## Local Setup

```bash
uv sync --locked
cp .env.example .env
uv run sql-assistant
```

The API starts on `http://127.0.0.1:8000`.

Health check:

```bash
curl http://127.0.0.1:8000/health
```

## Development Commands

```bash
uv run pytest
uv run ruff check .
uv run mypy src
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

## Current Scope

This repository starts fresh from the old `sql-mcp` prototype. The old project
remains useful as a reference, but this codebase is intended for the new
provider-agnostic platform architecture.
