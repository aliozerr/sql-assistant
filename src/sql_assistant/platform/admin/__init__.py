"""Platform administration ("super account") service layer.

Every read surface here is metadata-only by construction: the services expose
counts, statuses, timestamps, and token/latency aggregates, and never read
prompt text, SQL text, or query result data — not even for platform admins.
Audit metadata is passed through an explicit whitelist projection so leaking a
free-text field is structurally impossible.
"""
