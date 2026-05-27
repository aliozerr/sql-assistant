# Frontend Backlog

This document tracks frontend work that is still open, when it should be done,
and which backend or product phase it depends on.

## Completed

1. Email verification flow
   - Add the registration verification screen.
   - Add code verification and resend-code UI states.
   - Send verification codes through SMTP when configured.

## Before Phase 3

These items should be completed before starting the chat/message and query
pipeline foundation.

1. Frontend route and component split
   - Split the current dashboard surface into smaller route/page components.
   - Keep Auth, Overview, Connections, Metadata, Audit, and Chat shell separate.
   - Do this before the chat UI grows further.

2. Frontend smoke test
   - Cover login/register, email verification, workspace creation, connection
     forms, tab navigation, metadata view, audit view, and chat session creation.
   - Extend later when the real chat pipeline exists.

3. README update
   - Document frontend setup, backend setup, migrations, Docker Postgres,
     SMTP email verification, Groq support, test commands, and common local
     troubleshooting.

4. PR final check
   - Run backend tests, frontend tests, frontend build, and migrations.
   - Confirm manual smoke paths before opening or updating the PR.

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
