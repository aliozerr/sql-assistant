# Backend Smoke Test

Use this checklist after starting the local API to confirm the backend setup is
ready for frontend integration.

## Prerequisites

```bash
docker compose up -d postgres
uv run alembic upgrade head
uv run sql-assistant
```

The API should be available at `http://127.0.0.1:8000`.

## 1. Health

```bash
curl -s http://127.0.0.1:8000/health
```

Expected: `status` is `ok`.

## 2. Register And Login

```bash
curl -s -X POST http://127.0.0.1:8000/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"smoke@example.com","password":"correct-password","full_name":"Smoke User"}'
```

```bash
ACCESS_TOKEN=$(curl -s -X POST http://127.0.0.1:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"smoke@example.com","password":"correct-password"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['access_token'])")
```

```bash
curl -s http://127.0.0.1:8000/auth/me \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Expected: the current user response contains `smoke@example.com`.

## 3. Create Workspace And Session

```bash
WORKSPACE_ID=$(curl -s -X POST http://127.0.0.1:8000/workspaces \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -d '{"name":"Smoke Workspace"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['id'])")
```

```bash
SESSION_ID=$(curl -s -X POST http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/sessions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -d '{"title":"Smoke chat"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['id'])")
```

```bash
curl -s http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/sessions/$SESSION_ID \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Expected: the session response contains `Smoke chat`.

## 4. Check Provider Capabilities

```bash
curl -s http://127.0.0.1:8000/capabilities/providers
```

Expected: response includes LLM providers and database providers.

## 5. Create Connections

```bash
LLM_PROVIDER_ID=$(curl -s -X POST http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/llm-providers \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -d '{"name":"Smoke OpenAI","provider_type":"openai","api_key":"replace-with-api-key"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['id'])")
```

```bash
DATABASE_CONNECTION_ID=$(curl -s -X POST http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/database-connections \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -d '{"name":"Smoke SQLite","provider_type":"sqlite","database_name":"/tmp/sql-assistant-smoke.db"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['id'])")
```

Expected: both commands print a UUID.

## 6. Discover Metadata And Audit Logs

```bash
curl -s http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/database-connections/$DATABASE_CONNECTION_ID/schema \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

```bash
curl -s http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/database-connections/$DATABASE_CONNECTION_ID/routines \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

```bash
curl -s http://127.0.0.1:8000/workspaces/$WORKSPACE_ID/audit-logs \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Expected: metadata endpoints return JSON responses, and audit logs include
workspace/session/connection events. If the SQLite file does not exist or is not
readable, the metadata endpoint should return a controlled error response rather
than an application crash.
