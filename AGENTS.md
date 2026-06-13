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

## Suggested Defaults

- Keep security-sensitive files out of git, especially `.env` and real provider/database credentials.
- Run the smallest useful verification set for each change.
- Add or update tests for written functions so expected outputs and behavior are covered.
- Add concise docstrings for written functions and always include explicit return type hints when the return type is known.
- Prefer existing project patterns over introducing new abstractions.
