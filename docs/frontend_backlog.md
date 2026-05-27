# Frontend Backlog

This document tracks frontend work that is still open, when it should be done,
and which backend or product phase it depends on.

## Completed

1. Email verification flow
   - Add the registration verification screen.
   - Add code verification and resend-code UI states.
   - Send verification codes through SMTP when configured.

2. Frontend component split foundation
   - Extracted auth screen, dashboard section config, audit log list,
     connection list, metadata panels, and chat session shell.
   - `App.tsx` still owns dashboard state and handlers; extract a
     `Dashboard.tsx` container later when dashboard behavior changes again.

3. Frontend smoke checklist
   - Added `docs/frontend_smoke_test.md` for manual PR smoke coverage.

4. README update
   - Document frontend setup, backend setup, migrations, Docker Postgres,
     SMTP email verification, Groq support, test commands, and common local
     troubleshooting.

5. PR final check
   - Backend tests passed: `179 passed`.
   - Frontend build passed.
   - Frontend tests passed: `34 passed`.
   - Alembic upgrade head passed.

## Before Phase 3

No blocking frontend foundation items remain before starting the chat/message
and query pipeline foundation. Run the manual smoke checklist before merging
the frontend foundation PR.

## Phase 3 Dependent

These items should wait until the chat/message backend and query pipeline
contracts exist.

1. Real chat UI
   - Message input, message list, assistant loading state, error state, and
     persisted chat history.
   - Depends on chat message models and message/pipeline endpoints.

2. Query execution and result UI
   - Show generated SQL, validation status, execution result, and query errors.
   - Depends on SQL generation, validation, and execution API contracts.

3. Memory feedback UI
   - Show whether a question/SQL pair is candidate or approved.
   - Add approve/reject/edit controls when the memory workflow is ready.
   - Depends on memory candidate/approved backend endpoints.

## Later Phases

These items are useful but should not block Phase 3.

1. Visualization UI
   - Render table, line chart, pie chart, histogram, and other generic
     visualization outputs.
   - Depends on a stable visualization result contract.

2. Admin screens
   - Platform user/workspace/provider overview for admin users.
   - Depends on clearer admin API requirements.

3. Advanced routing
   - Move from hash tabs to URL routes such as `/workspaces/:id/chat`,
     `/workspaces/:id/metadata`, and `/workspaces/:id/audit`.
   - Should happen before the app has many deep-linkable pages.

4. Final visual polish
   - Browser screenshot pass across desktop, tablet, and mobile sizes.
   - Check long text, empty states, loading states, and narrow layouts.
