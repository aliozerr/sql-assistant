# Frontend UI Revision Plan

This document plans the UI revision branch after reviewing the downloaded
Lovable project and the current SQL Assistant frontend.

Lovable reference path:

```text
/Users/aliozer/Downloads/lovable-project-0aec3489-4769-4a95-ae29-a9542bdd32f0-2026-06-03
```

## Current Goal

Revise the SQL Assistant frontend to match the stronger Lovable design
direction while preserving the current application behavior, API contracts, and
testable state flow.

This is a planning slice only. It should not start the Phase 7 LLM judge work.

## Current Progress

- Planning branch created: `feature/frontend-ui-revision-plan`.
- Initial Lovable-inspired visual token and app shell pass is implemented.
- Auth, Overview, and Connections received the first visual revision pass while
  preserving current API and state behavior.
- Metadata, Audit, Chat, and Memory Review received the first visual revision
  pass with existing endpoint contracts preserved.
- Responsive/final polish pass tightened mobile layout behavior, long-content
  handling, and remaining light-theme token consistency.
- Landing, login, register, and verify-email screens now follow the Lovable
  light reference more closely while keeping the current auth API flow.
- Login failure trace was reviewed: the frontend reaches `/auth/login`, but the
  backend raises a PostgreSQL `OperationalError` against port `5433`; this is a
  local API/database service issue, not a Lovable UI regression.
- Audit logs received Lovable-style filter tabs, sturdier cards, and a bounded
  loading state to avoid the previous line-only loading surface.
- The duplicate dashboard topbar logout was removed; logout remains in the
  signed-in account card.
- Landing header chrome was removed, generated SQL contrast was improved, and
  the first dark theme implementation now covers core tokens and primary app
  surfaces with a theme toggle.
- Dark mode received a first page-level polish pass for forms, panels, audit,
  metadata, chat, memory, SQL trace, status badges, and destructive/success
  states.
- Active auth/dashboard dark surfaces received follow-up polish for primary
  gradients, SQL preview contrast, verification code surfaces, and placeholder
  tones.
- Final layout polish tightened audit log summary alignment and expanded the
  chat workspace so user/assistant message pairs and result tables require less
  scrolling.
- The dashboard-level workspace title band was removed, and Audit, Chat, and
  Metadata were recalibrated to keep desktop scrolling inside their local list
  panels instead of leaving extra page-level scroll space.
- Auth password inputs now include a show/hide control and a Caps Lock warning
  while preserving the existing login/register submit flow.
- Login/register success now persists the auth session by default so refresh
  tokens can survive reloads without a separate "keep me signed in" checkbox.
- Dark mode still needs a screenshot-driven manual pass before this branch is
  considered final.

## Source Review

Reviewed Lovable files:

- `package.json`
- `src/routes/_shell.tsx`
- `src/routes/_shell/overview.tsx`
- `src/routes/_shell/connections.tsx`
- `src/routes/_shell/metadata.tsx`
- `src/routes/_shell/audit.tsx`
- `src/routes/_shell/chat.tsx`
- `src/routes/_shell/memory.tsx`
- `src/routes/login.tsx`
- `src/components/AuthShell.tsx`
- `src/styles.css`

Reviewed current project files:

- `frontend/package.json`
- `frontend/src/App.tsx`
- `frontend/src/AuthScreen.tsx`
- `frontend/src/ChatSessionShell.tsx`
- `frontend/src/ConnectionList.tsx`
- `frontend/src/MemoryReviewPanel.tsx`
- `frontend/src/dashboardConfig.ts`
- `frontend/src/styles.css`

## Lovable Design Summary

The Lovable project is a React 19, Vite, TanStack Router, Tailwind 4, Radix,
and shadcn-style prototype. It uses mock data and route-level pages rather than
the current live API state model.

Useful design patterns:

- Full-height app shell with fixed left navigation.
- Compact numbered navigation entries with lucide icons.
- Work-focused page headers with eyebrow text, title, and right-side count
  badges.
- Dense surface panels using small-radius borders, mono metadata labels, and
  compact action controls.
- Strong chat layout with a session sidebar, routing bar, message stream,
  expandable SQL trace, and bottom composer.
- Memory review cards with clear status, confidence, metadata grid, and review
  actions.
- Metadata page split into table list and selected table/routines panels.
- Audit log cards that show event identity separately from metadata fields.
- A warmer paper/ember visual system with dark-mode tokens available.

Patterns to avoid importing wholesale:

- The TanStack Router structure, unless we deliberately re-scope routing later.
- The Tailwind/Radix dependency stack as a first step.
- Mock data and placeholder endpoint behavior.
- Lovable-specific runtime helpers and error-reporting files.
- Route-level auth model that would bypass the current remember-me,
  verification, and refresh-token behavior.

## Current Frontend Summary

The current frontend is a plain Vite React app with no router dependency. It
keeps application state in `Dashboard` inside `frontend/src/App.tsx` and renders
sections based on `activeSection` and URL hash.

Current strengths to preserve:

- Existing live API integration and auth/session refresh behavior.
- Workspace-scoped data loading and clearing on workspace switch.
- Provider/database capability handling.
- Chat session creation, deletion, selection, message loading, `/ask`, clear,
  SQL trace metadata, result rendering, and feedback controls.
- Memory review filtering, recommendations, feedback summaries, and review
  actions.
- Existing frontend test setup with Vitest.
- Minimal dependency footprint.

Current UI limitations the revision should address:

- Dashboard layout is visually less structured than the Lovable shell.
- Section pages do not share a strong header and panel language.
- Chat, memory, metadata, and audit surfaces can be denser and easier to scan.
- CSS is large and page-specific, so visual changes should be made carefully in
  slices.

## Migration Principles

- Keep live API behavior first; treat Lovable as visual reference, not source of
  truth.
- Keep the first UI revision dependency-light. Prefer CSS and existing React
  components before adding Tailwind/Radix/TanStack Router.
- Do not change backend endpoints for this UI revision.
- Do not change Phase 7 judge behavior or metadata contracts in this branch.
- Keep `docs/codex_handoff.md` local-only and uncommitted.
- Keep `.env`, provider keys, database passwords, SMTP secrets, and credentials
  out of git.
- Use small reviewable commits once implementation starts.

## Proposed Implementation Slices

### Slice 1: Shared Visual Tokens And Shell

Purpose:

- Establish the Lovable-inspired visual language without changing behavior.

Work:

- Update `frontend/src/styles.css` root tokens for background, canvas, surface,
  border, foreground, muted text, primary/accent colors, fonts, radius, and
  focus states.
- Revise the dashboard shell/sidebar to match the fixed left navigation pattern.
- Add icons and compact section numbers to navigation using existing
  `dashboardConfig.ts` plus lucide icons.
- Keep hash-based section switching for now.

Verification:

```bash
npm --prefix frontend run build
npm --prefix frontend test
```

### Slice 2: Shared Page Header And Panel Language

Purpose:

- Make all dashboard sections feel consistent before deeper page edits.

Work:

- Add small reusable presentational components if needed, such as a section
  header, count badge, status badge, and panel wrapper.
- Apply the header pattern to Overview, Connections, Metadata, Audit, Chat, and
  Memory.
- Keep cards at small radius and avoid nested-card layouts.

Verification:

```bash
npm --prefix frontend run build
npm --prefix frontend test
```

### Slice 3: Overview And Connections

Purpose:

- Move lower-risk pages first to validate the new visual system.

Work:

- Revise workspace overview into a two-column layout similar to Lovable:
  workspace selection plus selected workspace summary.
- Revise connection cards to use Lovable-style provider panels, compact fields,
  grouped saved-connection rows, icon actions, and clear test-result states.
- Preserve capability-driven fields, edit mode, secret handling, create/update,
  test, and delete behavior.

Verification:

```bash
npm --prefix frontend run build
npm --prefix frontend test
```

Manual smoke focus:

- Workspace create/select/delete.
- LLM and database create/update/test/delete.
- Secret fields do not display saved secrets.

### Slice 4: Metadata And Audit

Purpose:

- Improve scanability for database structure and activity review.

Work:

- Revise Metadata into a toolbar plus schema/routine panel layout.
- Preserve snapshot source/hash, empty states, error states, and discovery
  behavior.
- Revise Audit into event cards with separate event identity and metadata field
  rows.
- Preserve current audit metadata rendering and owner/admin access behavior.

Verification:

```bash
npm --prefix frontend run build
npm --prefix frontend test
```

Manual smoke focus:

- Metadata discovery and cached snapshot display.
- Audit entries render field/value metadata instead of raw JSON.

### Slice 5: Chat

Purpose:

- Apply the Lovable chat shell while preserving the full `/ask` workflow.

Work:

- Revise `ChatSessionShell.tsx` into a two-panel layout:
  session sidebar and conversation workspace.
- Keep session creation, deletion, selection, loading states, clear-chat,
  provider/database selectors, Enter/Shift+Enter behavior, and auto-scroll.
- Keep assistant result tables in the answer body.
- Keep SQL trace generated SQL and context signals, without duplicating result
  preview tables.
- Keep Useful, Neutral, and Not useful feedback behavior.

Verification:

```bash
npm --prefix frontend run build
npm --prefix frontend test
```

Manual smoke focus:

- Create/select/delete session.
- Ask question with valid connections.
- SQL trace opens and shows generated SQL, memory/history/safety/quality data.
- Feedback persists selected state.

### Slice 6: Memory Review

Purpose:

- Make memory candidates easier to evaluate before Phase 7 judge metadata
  arrives.

Work:

- Revise `MemoryReviewPanel.tsx` to use Lovable-style memory cards, compact
  filters, metadata grid, recommendation display, feedback summary, and review
  actions.
- Preserve candidate/approved/rejected/all filtering.
- Preserve manual-only approval and rejection.
- Prepare visual space for future `llm_judge` metadata without implementing it.

Verification:

```bash
npm --prefix frontend run build
npm --prefix frontend test
```

Manual smoke focus:

- Filter candidates by database and status.
- Open SQL/answer details.
- Approve/reject candidate.
- Confirm recommendations remain advisory only.

### Slice 7: Responsive And Final Smoke Pass

Purpose:

- Ensure the revised UI holds together on common desktop and mobile widths.

Work:

- Audit responsive behavior across auth, shell, overview, connections,
  metadata, audit, chat, and memory.
- Check long text, hashes, SQL blocks, tables, metadata rows, and buttons for
  overflow.
- Refresh `docs/frontend_smoke_test.md` only if the manual checklist changes.

Verification:

```bash
npm --prefix frontend run build
npm --prefix frontend test
```

Manual smoke focus:

- Full frontend smoke checklist.
- Browser pass on desktop and narrow viewport.

## Dependency Decision

Initial recommendation: do not add Tailwind, Radix, shadcn, or TanStack Router
in the first revision. The current app can adopt the Lovable visual system with
CSS and existing components while avoiding a broad dependency and routing
migration.

Revisit dependencies only if a later implementation slice shows a clear need
for a shared primitive, such as accessible dialogs, menus, tooltips, or
resizable panels.

## Branch And File Notes

- Planning branch: `feature/frontend-ui-revision-plan`
- Plan file: `docs/frontend_ui_revision_plan.md`
- Expected local-only handoff file: `docs/codex_handoff.md`
- Current unrelated untracked file to handle separately: `.DS_Store`

## Open Questions

- Should the revised UI keep hash-based navigation, or should a later branch
  introduce real client routing?
- Should dark mode from the Lovable reference be implemented now, or deferred
  until the light theme revision is stable?
- Should the auth page keep the current visual hero or move closer to the
  Lovable minimal auth shell?
- Should future Phase 7 `llm_judge` indicators be designed in the memory/chat
  UI during this revision, or deferred until backend metadata exists?
