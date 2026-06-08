from uuid import UUID

from sql_assistant.platform.workspace_invitation_service import (
    _invitation_lifecycle_lock_key,
)


def test_invitation_lifecycle_lock_key_normalizes_email() -> None:
    workspace_id = UUID("00000000-0000-0000-0000-000000000123")

    assert _invitation_lifecycle_lock_key(
        workspace_id,
        " Member@Example.com ",
    ) == _invitation_lifecycle_lock_key(workspace_id, "member@example.com")


def test_invitation_lifecycle_lock_key_fits_postgres_bigint() -> None:
    workspace_id = UUID("00000000-0000-0000-0000-000000000123")
    lock_key = _invitation_lifecycle_lock_key(workspace_id, "member@example.com")

    assert -(2**63) <= lock_key < 2**63
