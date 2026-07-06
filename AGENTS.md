# Collaboration Rules

These rules apply to Codex-assisted work in this repository.

## Change Size

- Prefer small, reviewable changes.
- Before editing files, explain what will change and why.
- Split larger features into clear steps instead of changing many areas at once.
- After each meaningful step, summarize touched files and behavior impact.

## Explanations

- Describe what changed, where it changed, and which nearby modules/scripts may be affected.
- Mention verification commands and their results.
- Call out assumptions, risks, and follow-up work explicitly.

## Git Workflow

- Do not develop directly on `main`.
- Before starting a new task, fetch/pull the latest repository state.
- Create a focused branch for the task, using names such as:
  - `feature/...`
  - `fix/...`
  - `chore/...`
  - `docs/...`
- Push the task branch and merge through a pull request.
- Do not push to GitHub unless the user explicitly asks.
- Attribute commits to the repository owner only. Do not add `Co-Authored-By:`
  trailers for AI assistants (e.g. Claude/Codex) to commit messages or PR
  descriptions, and keep those assistants out of the contributor list.
- Assistants must never merge pull requests: push the branch, write the PR
  body to a file, and let the repository owner open and merge the PR.
- Never read, extract, or pipe credentials from credential stores (macOS
  keychain, git credential helpers) — not even "transiently" to authenticate
  `gh`. If a tool needs auth the environment does not provide, stop and hand
  the command to the owner.

## Dependency Workflow

- Use `uv` for Python dependencies.
- Do not manually edit `requirements*.txt`.
- Add or remove packages through `uv add`, `uv add --dev`, or `uv remove`, then regenerate exported requirements.

## Migration Workflow

- Alembic revision IDs must fit the default `alembic_version.version_num` column.
- Keep each `revision` string at 32 characters or fewer. Prefer compact IDs such as `0017_query_memory_hash` over long descriptive IDs.
- After creating or renaming a migration, run `uv run alembic heads` and `uv run alembic upgrade head` locally before treating the migration as ready.
- After any model/schema change, chain the new migration onto the current head:
  set its `down_revision` to the existing single head so the head advances
  linearly. `uv run alembic heads` must report exactly one head — never leave
  branching or multiple heads (this has broken upgrades before). When in doubt,
  generate the revision with `uv run alembic revision --autogenerate` so the
  `down_revision` is wired to the current head automatically, then review it.
- When parallel branches each add a migration, whichever merges second must be
  re-chained onto the new head (rename the file, update `revision`/
  `down_revision`) before its PR is opened; verify with `upgrade head` /
  `downgrade -1` / `upgrade head` against the dev database.
- Postgres enum pitfalls (both have bitten this repo): a new table column
  using an explicitly created enum type must use
  `postgresql.ENUM(..., create_type=False)` or `create_table` emits a second
  `CREATE TYPE` and the migration fails; adding a value to an existing enum
  follows the `ALTER TYPE ... ADD VALUE IF NOT EXISTS` precedent (0007/0028)
  with a documented no-op downgrade.

## Security Invariants

- Every surface that executes SQL against a user database — existing or new
  (endpoints, cron/maintenance runners, background jobs) — must pass the full
  gate chain in order: `validate_readonly_sql` →
  `evaluate_generated_sql_safety` → the data access policy evaluator →
  `execute_readonly_query`. Reuse these functions; never fork or re-implement
  the checks. A new execution surface that skips a gate is a security bug
  even if every existing test passes (this exact gap shipped once via saved
  reports and had to be hot-fixed).
- Fail closed: when authorization or policy cannot be evaluated precisely
  (missing user context, unresolvable SQL references, missing schema
  snapshot), deny — never guess open.
- Do not leak existence: "not found" and "not allowed" must be the same 404
  on direct access, and restricted objects must be absent from list/selector
  responses (filter at query level, not after serialization).
- Public payloads go through the metadata sanitizer
  (`build_public_chat_query_metadata` conventions); audit metadata carries
  ids, statuses, and hashes only — never SQL result data or secrets.

## Pipeline Conventions

- Optional LLM stages (judge, visualization, follow-ups, and future peers)
  must never fail or block the pipeline: on any provider/parse error they
  degrade to a `skipped`/`error` status object shaped like their sibling
  stages' metadata.
- Prompt files in `src/sql_assistant/prompts/` keep the house style: strict
  JSON output contract with `{{...}}`-escaped braces, explicit rules, bounded
  and secretless context. New placeholders must be rendered by every caller
  of that prompt (`str.format` raises on missing keys).

## Frontend Conventions

- Unit tests are pure-function vitest only — no jsdom/testing-library; extract
  logic into `lib/` helpers so it is testable.
- Heavy or rarely-used dependencies (charts, exporters) are lazy-loaded via
  dynamic `import()` so they land in their own bundle chunk; verify the main
  bundle does not grow.
- Style with the existing CSS variables/design tokens; check dark theme.

## Verification Gates

Before opening any PR, run and report:

- Backend: `uv run pytest`, `uv run ruff check src tests migrations`,
  `uv run mypy src`; when a migration is touched, the alembic round-trip
  (`upgrade head` / `downgrade -1` / `upgrade head`) plus `alembic heads`.
- Frontend (when touched): `npm --prefix frontend run build` and
  `npm --prefix frontend test`.
- Exercise the changed behavior itself at least once (a real request, a real
  file, a real chart) — green tests alone do not prove the feature works.

## Suggested Defaults

- Keep security-sensitive files out of git, especially `.env` and real provider/database credentials.
- Run the smallest useful verification set for each change.
- Add or update tests for written functions so expected outputs and behavior are covered.
- Add concise docstrings for written functions and always include explicit return type hints when the return type is known.
- Prefer existing project patterns over introducing new abstractions.
