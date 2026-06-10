# Frontend Smoke Test

Use this checklist before opening the frontend foundation PR and after changes
that touch auth, workspace, connections, metadata, audit logs, metrics, chat, or
memory review UI.

## Setup

Start the backend:

```bash
uv run sql-assistant
```

Start the frontend:

```bash
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173
```

Open:

```text
http://127.0.0.1:5173
```

## Authentication

1. Open the create-account tab.
2. Enter a weak password and confirm the create button stays disabled or the
   password checklist shows unmet requirements.
3. Register with a valid password.
4. Confirm the email verification screen appears.
5. Confirm the verification code arrives by email when SMTP is configured.
6. Submit the verification code.
7. Confirm the dashboard loads.
8. Log out.
9. Sign in with the same account.
10. Test "Keep me signed in" by refreshing the browser after login.

Expected:

- Register returns the user to email verification before dashboard access.
- Verify-email success opens the dashboard.
- Logout clears the current browser session.
- Remember-me persists only when checked.

## Workspace

1. Create a workspace.
2. Confirm it appears in the workspace list.
3. Create enough workspaces to trigger the list scroll area.
4. Confirm the selected workspace panel does not grow vertically with the list.
5. Delete a workspace.
6. Confirm it disappears from the list.
7. With a second account, create a workspace with the same name as the first
   account used.

Expected:

- Same user cannot create duplicate workspace slugs.
- Different users can create the same workspace name/slug.
- Workspace delete updates the UI without a full page reload.

## Workspace Access

1. Sign in as a workspace owner or admin.
2. Open the Workspace access section.
3. Confirm the member list shows owner/admin/member rows.
4. As owner, change a non-owner member role between `member` and `admin`.
5. As owner, remove a non-owner member.
6. As admin, confirm member role and remove controls are visible but disabled
   or unavailable.
7. Create an invitation for an email address with the `member` role.
8. Create a second invitation with the `admin` role if available.
9. Confirm the one-time invitation link appears after creation and can be
   copied.
10. Confirm pending invitations show email, role, status, and expiration.
11. Revoke a pending invitation.
12. Open a valid invitation link in another browser session.
13. For an existing account, sign in from the invite screen and confirm the
   accepted workspace becomes selected.
14. For a new account, register and verify email from the invite screen, then
    confirm the accepted workspace becomes selected.
15. While signed in as a different email address, open the invitation link and
    confirm the app asks you to sign out and use the invited email before
    accepting the invite.
16. Sign in as a non-admin member and revisit the workspace area.

Expected:

- Role selection is explicit and limited to `member` or `admin`.
- `owner` is not offered as an invite role.
- Owner membership cannot be demoted or removed from the UI.
- Raw invitation tokens appear only immediately after create.
- Revoked or expired invitations cannot be accepted.
- Invitation links cannot be silently accepted by a different signed-in email.
- Non-admin members cannot see or use workspace access management actions.

## Connections

1. Open the Connections section.
2. Create an LLM provider connection.
3. Confirm managed providers hide base URL when custom base URL is not
   supported.
4. Confirm Groq and OpenAI-compatible provider options are present.
5. Create a database connection.
6. Confirm saved connections show Test, Update, and Delete actions.
7. Confirm Update and Delete sit below Test, with Update first and the two
   buttons not wider than the Test button.
8. Run Test on each saved connection.
9. Edit a saved connection, submit Update and test, and confirm the form resets.
10. Delete a saved connection.

Expected:

- Connection lists update after create/delete.
- Test result messages render under the relevant connection.
- Update/Delete actions stay visually grouped under Test.
- Secret fields never display saved secrets back to the user.

## Metadata

1. Open the Metadata section.
2. Select a database connection.
3. Click Discover metadata.

Expected:

- The Discover metadata button is compact and does not stretch the toolbar.
- Schema and routine panels show empty states before discovery.
- Successful discovery fills table/routine panels.
- Schema and routine panels show whether metadata came from a fresh or cached
  snapshot, plus a short hash.
- Returning to Metadata after reload/login can show cached schema and routine
  snapshots without rediscovery.
- Failed discovery shows a visible error message.

## Audit Logs

1. Open the Audit logs section.
2. Create or delete a workspace resource to generate activity.
3. Refresh or revisit the Audit logs section.

Expected:

- Audit entries show event names and timestamps.
- Metadata renders as field/value rows, not raw JSON blobs.
- Empty audit logs show a clear empty state.

## Metrics

1. Open the Metrics section as a workspace owner or admin.
2. Confirm summary cards render success rate, total tokens, average latency,
   and failed event count.
3. Confirm token usage, operation breakdown, status split, and provider/model
   comparison charts render from backend summary data.
4. Confirm Recent maintenance jobs renders workspace-scoped maintenance runs or
   a stable empty state that does not imply chat/LLM/query logs appear there.
5. Ask a chat question, then revisit Metrics and confirm event counts or token
   totals update after refresh.
6. Sign in as a non-admin member and revisit Metrics.

Expected:

- Metrics are visible only to owner/admin users.
- The Metrics section does not expose provider keys, database credentials, raw
  prompt text, raw result rows, maintenance metadata, or cost estimates.
- Empty workspaces show stable empty or `n/a` states instead of chart crashes.
- Charts remain within the workspace viewport on desktop and mobile widths.
- Maintenance status shows bounded, secretless run summaries.

## Chat

1. Open the Chat section.
2. Create a chat session.
3. Select the session from the left list.
4. Select an LLM provider and database connection.
5. Type a question and press Enter.
6. Type a multi-line question using Shift+Enter.
7. Confirm assistant responses can show pipeline badges and SQL trace details.
8. Open SQL trace details and confirm Phase 4/7 context cards can show memory,
   history, safety, quality, and judge summaries when metadata is present.
9. Confirm the Memory trace detail can show the retrieval backend, such as
   `Pgvector` or `Json Python`, plus the top match score when approved-memory
   metadata is present.
10. When visualization metadata is present with `status=chart`, confirm the
    assistant message shows a Chart/Table toggle with Table selected by
    default.
11. Switch from Table to Chart and back, then confirm the chart renders without
    horizontal page overflow and the same result rows remain available as a
    table fallback.
12. Confirm SQL trace shows generated SQL and does not duplicate the result
    table preview.
13. If Safety, Quality, or Judge is warning/failed, confirm the warning or issue
    text is visible in the trace card.
14. Mark an assistant answer Useful, Neutral, then Not useful.
15. Clear the session messages.
16. Delete the session.

Expected:

- New sessions appear in the list.
- Selected session details render on the right.
- Non-admin members can use admin-created workspace LLM/database connections in
  chat, but they cannot manage those connections from Connections or Metadata.
- If LLM/database setup is incomplete, setup requirements are shown.
- Enter sends the message; Shift+Enter keeps a new line in the input.
- Successful responses show structured result metadata when available.
- Validated visualization metadata can render a chart, but table fallback stays
  available.
- SQL trace details expose generated SQL, approved-memory usage, retrieval
  backend, top memory score, recent-history usage, safety warning details,
  quality warning details, and judge score/issues when backend metadata is
  present.
- Result tables render in the assistant message body, not duplicated inside SQL
  trace.
- Feedback controls persist the selected Useful/Neutral/Not useful state.
- Clear removes messages from the selected session without deleting the session.
- Delete removes the session from the list.

## Memory Review

1. Open the Memory section after at least one successful chat query.
2. Filter by database connection.
3. Filter by candidate, approved, rejected, and all statuses.
4. Filter by review queue: Ready to approve, Needs review, Likely reject, and
   Approved at risk.
5. Open SQL and answer details for a candidate.
6. Copy generated SQL from the details section.
7. Confirm feedback summary is visible when the source assistant answer has
   Useful, Neutral, or Not useful feedback.
8. Confirm recommendation label and review hint explain what to inspect before
   approval.
9. Approve a candidate.
10. Reject another candidate if available.

Expected:

- Candidate rows show question, SQL hash, schema hash, confidence, row count,
- duration, health, feedback summary, and advisory recommendation.
- Queue filters narrow the list without changing memory status.
- Health can show healthy, stale schema, negative feedback, judge warning,
  quality warning, safety warning, or unknown.
- SQL copy copies the generated memory SQL.
- Approved/rejected rows update without a full page reload.
- Review actions create audit log entries.

## Automated Checks

Run:

```bash
npm --prefix frontend run build
npm --prefix frontend test
```

If Vitest fails with a Vite `.vite-temp` permission error inside Codex, rerun
the command from a normal terminal or outside the sandbox.
