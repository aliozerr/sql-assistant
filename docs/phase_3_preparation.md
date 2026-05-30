# Phase 3 Preparation

This document turns the Phase 3 direction into small, reviewable implementation
slices. Phase 3 should start with persistent chat messages, then add the query
pipeline around that stable message contract.

## Goal

Build the first real chat and query foundation:

- Persist user and assistant messages inside workspace-scoped chat sessions.
- Add an API surface for listing and creating chat messages.
- Prepare the request contract that will later run SQL generation, validation,
  execution, answer synthesis, and query memory.
- Keep provider credentials, database credentials, and generated SQL audit-safe.

## Current Starting Point

Already available:

- Auth, refresh tokens, email verification, and current-user lookup.
- Workspace membership and owner/admin/member role checks.
- Workspace-scoped chat sessions.
- Encrypted LLM provider connections.
- Encrypted database connections.
- Database connection tests and metadata discovery.
- Prompt templates for SQL generation, answer synthesis, and metadata summary.
- Read-only SQL validator foundation.
- Frontend chat session shell.

Not available yet:

- Chat message model or migration.
- Message list/create endpoints.
- User question submission endpoint.
- SQL generation orchestration.
- SQL execution against selected workspace database connections.
- Query memory persistence or vector search.
- Real frontend message list/input flow.

## Implementation Slices

### Slice 1: Chat Message Persistence

Backend:

- Add a `ChatMessage` model linked to `workspace_id`, `chat_session_id`, and
  `user_id`.
- Add message role values such as `user`, `assistant`, and `system`.
- Store message content, optional metadata JSON, and timestamps.
- Add Alembic migration for the new table and indexes.
- Add service functions for creating and listing messages.
- Add route endpoints:
  - `GET /workspaces/{workspace_id}/sessions/{chat_session_id}/messages`
  - `POST /workspaces/{workspace_id}/sessions/{chat_session_id}/messages`
- Enforce that users can only access their own workspace/session messages.
- Add audit logs for message creation only if useful and not noisy.

Tests:

- Message model relationships and defaults.
- Message service ordering and ownership boundaries.
- Route auth, workspace access, session access, create, list, and not-found
  behavior.

### Slice 2: Frontend Message Shell

Frontend:

- Add API client functions and TypeScript types for chat messages.
- Extend the chat shell with message list and user input.
- Load messages when a chat session is selected.
- Create user messages through the new backend endpoint.
- Show empty, loading, and error states.

Tests:

- API client request shape.
- Message type helpers if added.
- Basic UI behavior can stay manual until components are split further.

### Slice 3: Query Request Contract

Backend:

- Add a request schema for asking a question in a chat session.
- Require selected LLM provider connection and database connection ids.
- Verify both connections belong to the same workspace.
- Persist the user question as a message.
- Return a placeholder assistant response until the SQL pipeline is wired.

This slice should avoid fake SQL generation. The goal is to lock the contract
before adding the execution pipeline.

### Slice 4: SQL Pipeline Skeleton

Backend:

- Load schema/routine context for the selected database connection.
- Render the SQL generation prompt.
- Call the selected LLM provider through the existing LLM client.
- Parse the LLM response as structured JSON.
- Run `validate_readonly_sql`.
- Persist assistant status metadata.

No database execution should happen until validation and execution guardrails are
explicitly tested.

### Slice 5: Read-Only Execution Foundation

Backend:

- Add connector-level read-only execution with timeout and row limit.
- Execute only validated SQL.
- Return result rows and metadata in a bounded response shape.
- Add audit logs for generated SQL hash, validation status, execution status,
  duration, and row count without logging secrets.

### Slice 6: Answer Synthesis

Backend:

- Render the answer synthesis prompt from question, SQL, result, and execution
  metadata.
- Call the selected LLM provider.
- Persist the assistant answer message with safe metadata.
- Return both the answer and execution metadata to the frontend.

## Suggested First Branch Scope

Keep the first Phase 3 PR limited to Slice 1:

- `ChatMessage` model.
- Migration.
- Service functions.
- Message list/create routes.
- Tests.
- README or handoff update if endpoint usage changes.

This creates the foundation without mixing in LLM calls, SQL parsing, database
execution, and frontend state changes at the same time.

## Verification Commands

Run the smallest useful set while developing Slice 1:

```bash
uv run pytest tests/test_chat_message_service.py tests/test_chat_message_routes.py
uv run pytest tests/test_platform_models.py tests/test_chat_session_routes.py
uv run ruff check .
uv run mypy src tests
```

Before opening a PR, run:

```bash
uv run pytest
npm --prefix frontend run build
npm --prefix frontend test
uv run alembic upgrade head
```

## Decisions To Keep In Mind

- Do not push directly to `main`.
- Do not expose provider or database secrets in responses, logs, or frontend
  storage.
- Keep query memory out of Slice 1; model it only after the message and query
  contracts are stable.
- Keep MCP out of Phase 3 implementation. MCP should wrap stable backend
  capabilities later, not define the core behavior.
- Prefer explicit contracts and tests over broad refactors.
