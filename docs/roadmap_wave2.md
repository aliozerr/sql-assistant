# Wave 2 Roadmap — Quality, Trust & Platform Program

> Durable program state for the second multi-agent development wave. This file
> is the source of truth if conversation context is lost: it carries the root
> causes, batch briefs, model contract, status, and the Wave-3 backlog.
> Updated by the orchestrator at every batch boundary.

## Status — WAVE 2 COMPLETE

| Batch | PR | Status |
|---|---|---|
| Step 0 roadmap + AGENTS.md rules | #53 | **merged** |
| F1 platform/ reorg (49 modules → 7 subpackages) | #54 | **merged** |
| F2 App.tsx → domain hooks (4295 → 599 lines) | #55 | **merged** |
| A1 Turkish grounded answers (`response_language`, value-bearing fast path, `result_preview`) | #56 | **merged** |
| A2 eval dataset framework (linter, objective tiers, 30-case Pagila golden set) | #57 | **merged** |
| B1 follow-up schema grounding + hallucination filter | #58 | **merged** |
| B2 chart overhaul (hybrid selection, 5 new types, tr-TR formatting) | #59 | **merged** |
| C1 platform-admin API (metadata-only console, auditor role, suspension) | #60 | **merged** |
| C2 platform-admin UI (lazy Platform section) | #61 | **merged** |
| D improvement telemetry (`product_signals`, 6 signal types, opt-out) | #62 | **merged** |
| E closing pass: fixes PR `fix/wave2-closing-frontend` + this doc update | — | in flight |

End state: 957 backend + 209 frontend tests green on merged main; alembic head
`0038_product_signals`; migrations added this wave: 0036 (response_language),
0037 (platform_auditor), 0038 (product_signals + telemetry flag).

### Closing-review findings (Batch E)
- Fixed in `fix/wave2-closing-frontend`: (1) deleting a connection blanked the
  metadata/ER view even for unrelated connections; (2) ignored
  `frame-ancestors` directive in the CSP meta tag (belongs in HTTP headers at
  deploy); (3) stale saved-reports flash after workspace switch; (4)
  MetricsDashboard kept Recharts in the main bundle — now lazy.
- Resolved earlier without action: feedback-closure race (fixed during F2);
  dead `askChatQuestion` import (removed during F2; the api helper stays, it
  is tested and is the documented non-streaming variant).
- **S6 (JWT → httpOnly cookie) re-deferred to Wave 3, explicitly:** it is an
  auth-architecture change (cookie transport + CSRF strategy + refresh-flow
  rework) that must be its own focused PR with dedicated review, not a
  wave-tail rider. Risk unchanged since the original deferral; Wave 3's SaaS
  hardening scope (S2b, retention, Redis, quotas) is its natural home.

Wave 1 shipped PRs #46–51 + the saved-report policy fix.

## Model contract

- **Easy/medium tasks → Opus 4.7, effort `xhigh`** via `.claude/agents/dev-opus47.md`
  (`model: claude-opus-4-7`, `effort: xhigh`). Agent definitions register at
  session start only; **fallback when unavailable mid-session:**
  `general-purpose` agent + `model: "opus"` (= Opus 4.8) with NO max-thinking
  directive (≈ medium effort — the user's stated fallback).
- **Hard tasks → Opus 4.8, effort `xhigh`**: `general-purpose` +
  `model: "opus"` + "ultrathink" directive.
- **Security-subtle tasks → Fable directly.** If Fable is unavailable, fall
  back to Opus 4.8 at the maximum available effort (`max` if accepted, else
  `xhigh` / "ultrathink"), with a tight brief and mandatory Fable review
  before the PR is handed over.
- Flow per batch: isolated git worktrees, background agents, branch + PR body
  written to the session scratchpad, **no `gh`/credential access** (the user
  opens PRs from the compare URL; body via `pbcopy`), user merges, orchestrator
  reviews every diff first, cleanup between batches, migration numbers
  coordinated by the orchestrator (single alembic head at all times).
- Conventions (AGENTS.md): commits attributed to the repo owner only, no
  Co-Authored-By trailers, no AI attribution anywhere; main is protected.

## Root causes being fixed (verified in code)

1. **English answers / "has data but won't answer" / broken referential
   follow-ups — one root region.** The default fast path answers with the
   pre-execution `explanation` (`query_pipeline_service.py`, "Default fast
   path" comment ≈ line 1055): it describes what the query *does*, not what
   the results *are*, and `sql_generation.md` imposes no language on
   `explanation` (answer synthesis, which does say "user's language", is off
   by default). `conversation_context_service._sql_summary` carries only
   `sql_hash`/`explanation`/`columns`/`row_count` — **no result values** — so
   a follow-up like "bu filmle ilgili…" cannot resolve which film; the model
   invents ids (observed: id=1).
2. **Follow-up suggestions hallucinate columns** (e.g. "yaş" on Pagila):
   `followup_suggestions.md` receives only the *result profile* columns; the
   schema of the touched tables is never injected, so "don't invent columns"
   is unenforceable.
3. **Chart bias & polish:** allowed types are
   metric/bar/line/pie/donut/histogram/table
   (`visualization_service.py:84`); selection is LLM-only and biases to bar;
   no tr-TR number/date formatting; no area/stacked/grouped/scatter/combo.
4. **No platform-admin surface:** `PlatformRole.ADMIN` exists
   (`platform/models.py:26`) but usage_events/audit/metrics are all
   workspace-scoped; no cross-tenant console, no suspension surface.
5. **Eval dataset discipline:** dataset questions must be provably answerable
   from the pinned source DB (no out-of-range literals like "1997 sales" when
   data spans 2000–2023); difficulty tiers need objective, SQL-derived
   boundaries; regressions need a CI gate.
6. **Improvement telemetry:** the highest-value learning signals (user-edited
   SQL diffs, clarification outcomes, chip click-through, chart overrides,
   repair pairs) are not captured today.
7. **Structural debt:** `src/sql_assistant/platform/` ≈ 45 flat modules;
   `frontend/src/App.tsx` ≈ 4k lines. Reorganized first, else every later PR
   pays conflict tax.

## Batch briefs

### F1 `refactor/platform-packages` — mechanical, zero logic change
Move `src/sql_assistant/platform/*` into subpackages; one-shot move +
repo-wide import rewrite, no compatibility shims. `models.py` / `schemas.py`
stay at `platform/` root. Target layout:

- `platform/query/` — query_pipeline_service, query_safety_service,
  query_execution_service, chat_sql_rerun_service, query_coverage_service,
  quality_judge_service, llm_judge_service, visualization_service,
  followup_suggestion_service, answer_synthesis_service, prompt_context,
  query_llm_support, query_sql_analysis, query_schema_context_service,
  conversation_context_service
- `platform/memory/` — query_memory_service, query_memory_retrieval_service,
  query_memory_context_service, query_memory_recommendation_service,
  query_memory_embedding_service, embedding_service
- `platform/governance/` — data_access_policy_service
- `platform/reporting/` — saved_report_service, report_schedule_service,
  dashboard_service
- `platform/workspace/` — service, workspace_member_service, session_service,
  chat_message_service, chat_message_feedback_service
- `platform/metadata/` — database_metadata_service, schema_snapshot_service,
  routine_snapshot_service, database_connection_service,
  database_connection_test_service, llm_provider_service,
  llm_provider_test_service, capabilities
- `platform/observability/` — usage_event_service, audit_service,
  metrics (if module exists under platform), rate_limit_service,
  abuse_guard_service, metadata_sanitizer

Check alembic `env.py` imports and `platform/__init__.py` exports. Gate:
byte-identical behavior — full suite passes without ANY test edit beyond
import paths; ruff/mypy clean. **If a test needs a behavioral change, that is
a logic change — revert.**

### F2 `refactor/app-domain-hooks` — App.tsx split, no visual change
Extract per-domain hooks/sections from `frontend/src/App.tsx` into
`frontend/src/app/` (connections admin incl. access + policy cards, metadata
section, chat wiring, workspace admin, reports/dashboards, auth/session
shell). Existing sibling components untouched where possible. Gate: build +
all frontend tests + manual smoke of every section; bundle size ±2%.

### A1 `feature/turkish-grounded-answers` — the trio fix (pipeline core)
- Workspace setting `response_language` (`auto|tr|en`, default `auto` =
  mirror the user's question language). Workspace column + migration 0036;
  exposed in workspace settings UI minimally.
- `sql_generation.md`: explanation must follow the response language;
  clarification directive gains: "if the question references a previous
  result ('bu film', 'o müşteri') and the referent cannot be resolved from
  the conversation context, ask a clarification — NEVER invent identifiers."
- Deterministic value-bearing fast-path answer: renderer that produces a
  natural-language answer **containing actual result values** for small
  results (≈ ≤5 rows × ≤6 cols), localized number/date formatting
  (tr-TR/en-US); larger results: explanation + compact top-rows summary.
  Answer-synthesis prompt gets the same language binding.
- `conversation_context_service._sql_summary`: bounded `result_preview`
  (first 3 rows, per-cell truncation, ≈300-char cap) only when execution
  succeeded (preserve the no-execution guard added by clarification work).
- Tests: per-language prompt rendering; renderer locale/truncation; context
  preview bounds; pipeline test where a referential follow-up sees previous
  values.

### A2 `feature/eval-dataset-framework`
- `src/sql_assistant/evaluation/dataset_lint.py` + CLI entrypoint: gold SQL
  parses (sqlglot), executes on the pinned DB, returns non-empty unless
  `expects_empty`; literals validated against actual min/max data ranges;
  dataset pinned to `schema_hash`.
- Difficulty auto-classifier from gold SQL (sqlglot): easy = single table,
  no join; medium = ≤2 joins / GROUP BY / top-N / date functions; hard = ≥3
  joins or subquery/CTE/window/set-op. Linter enforces declared tier =
  computed tier. Category tags: aggregation, time-series, top-N, ratio,
  negation, empty-result, clarification-expected.
- CI: GitHub Actions workflow — linter always; deterministic classifier
  tests; full EX benchmark runs stay manual.
- Starter Pagila golden set (~30 questions across tiers), linter-validated.

### B1 `feature/followup-schema-grounding`
- Inject the executed SQL's touched tables + their full column lists
  (via `query_sql_analysis` + `load_database_schema_snapshot_or_live`) into
  `followup_suggestions.md`; harden the rule to "answerable ONLY with the
  listed tables/columns".
- Conservative deterministic post-filter: drop suggestions containing
  identifier-like tokens matching no schema table/column.
- Tests: hallucinated column filtered; grounded pass; prompt carries columns.

### B2 `feature/chart-overhaul`
- Hybrid selection: deterministic pre-classifier on the result profile
  (temporal → line/area; 1×1 numeric → metric; category+numeric ≤6 →
  donut/pie; two numerics → scatter; cat×cat×numeric → stacked/grouped bar;
  else bar/table); LLM planner as tie-breaker only; decision + reason in
  visualization metadata.
- New types end-to-end: `area`, `stacked_bar`, `grouped_bar`, `scatter`,
  `combo` (backend enum + validation; Recharts components in
  `ChatVisualizationChart.tsx`, stays lazy-loaded).
- Polish: locale formatting tied to `response_language` (tr-TR separators),
  axis titles, tooltips, palette tokens, label truncation, PNG download
  (SVG→canvas, avoid heavy deps), dark-theme contrast. Read the `dataviz`
  skill before writing chart code.

### C1 `feature/platform-admin-api`
- `require_platform_admin` dependency; router `api/routes/platform_admin.py`.
- **Metadata-first privacy: expose usage/status/counts, never query contents
  or result data.** Endpoints: platform overview (user/workspace/connection
  counts + 30-day usage time series from `usage_events`), user detail
  (workspaces, roles, connections count, usage, last activity), platform-wide
  audit explorer (filters + pagination), deactivate/reactivate user
  (`User.is_active`, token validation rejects inactive users fail-closed),
  remove workspace membership.
- `PLATFORM_AUDITOR` added to `PlatformRole` (read-only console) — migration
  0037 (`ALTER TYPE ... ADD VALUE`, 0007/0028 precedent); grant/revoke
  auditor endpoint (admin only). All admin actions audited
  (`platform_admin.*` events).

### C2 `feature/platform-admin-ui`
"Platform" section for platform admin/auditor on the post-F2 App structure:
overview dashboard (Recharts, MetricsDashboard patterns), users table +
detail drawer, audit explorer, destructive actions behind ConfirmDialog,
read-only mode for auditors.

### D `feature/improvement-telemetry`
- Capture at metadata/hash level (never result data): edited-SQL diff pairs
  (rerun path), clarification outcome pairs, follow-up chip clicks, chart
  override events, repair before/after SQL + error class, policy/access
  denial counts.
- Workspace opt-out `improvement_telemetry_enabled` (default on; document in
  `.env.example`/README with a KVKK note). Storage: new `product_signal`
  table or usage_events extension — migration 0038. Aggregations consumable
  by the C console.

### E — Orchestrator closing pass (Fable)
Cross-feature review (A1 language × B2 locale; A1 result_preview × D privacy;
C1 suspension × auth flows; B1 filter × chips UX), S6 JWT→httpOnly-cookie
migration if capacity allows (else re-defer explicitly here), findings
dispatched per contract, this doc + program memory updated to final state.

## Sequencing rationale
F1→F2 first (everything else touches those surfaces). A1 before B1/B2 (they
consume `response_language` + context changes). A2 early so later prompt
changes get regression coverage. C after B; C2 after C1. D last among
features (touches many surfaces). E closes.

## Verification per batch
Backend: `uv run pytest` · `uv run ruff check src tests migrations` ·
`uv run mypy src` · alembic `upgrade head` / `downgrade -1` / `upgrade head`.
Frontend (when touched): `npm --prefix frontend run build` +
`npm --prefix frontend test`; watch bundle size. Batch-specific smoke:
A1 — Turkish question → Turkish answer with real values → "bu X" follow-up
resolves; B1 — no follow-up mentions non-schema columns; B2 — time series →
line chart with tr-TR ticks; C1 — suspended user's token rejected;
D — flag off ⇒ no signals stored. Migration numbers: 0036 (A1), 0037 (C1),
0038 (D) — renumbered at merge time if order shifts; single head always.

## Wave 3 backlog (updated at wave close)
Redis-backed rate limiting + real job queue for schedules; workspace
quotas/billing (Stripe later); answer caching (normalized question, short
TTL); query cancellation UI; UI i18n via react-i18next (tr/en); user-facing
error dictionary (technical → friendly localized messages); onboarding flow
(demo Pagila connection + first-question tour); S2b register enumeration;
**S6 JWT → httpOnly cookie migration (re-deferred from Batch E — see
closing-review findings above for reasoning; treat as an early Wave-3 item)**;
data retention policies; backups/DR; Slack/Teams, Google Sheets, Stripe
integrations; SaaS robustness suite (hypothesis property tests on
validator/policy engine, adversarial schema fixtures, LLM fault injection,
k6/locust load tests).

Carried over from this wave's agent reports:
- Migrate the legacy 150-case northwind/pagila eval datasets under the linter
  gate (add schema_hash, reconcile hand-assigned tiers with computed ones).
- Consider per-user telemetry opt-out (current flag is workspace-level).
- Set `frame-ancestors` (and friends) via HTTP response headers at deploy —
  the CSP meta tag cannot carry it (removed in the closing-fixes PR).
- Combo chart type is renderable/validated but not classifier-emitted;
  revisit once telemetry shows real demand.
- A few throwaway smoke users remain in the dev database (no self-delete
  endpoint); clean manually or via the platform console.
