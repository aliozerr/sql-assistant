from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy.orm import Session

from sql_assistant.core.config import get_settings
from sql_assistant.db.session import SessionLocal
from sql_assistant.platform.audit_service import prune_old_audit_logs


def prune_audit_logs(
    session: Session,
    retention_days: int,
    *,
    now: datetime | None = None,
) -> int:
    """Prune expired audit logs and commit the transaction."""

    deleted_count = prune_old_audit_logs(session, retention_days=retention_days, now=now)
    session.commit()
    return deleted_count


def main(argv: Sequence[str] | None = None) -> None:
    """Run the audit log retention maintenance command."""

    settings = get_settings()
    parser = argparse.ArgumentParser(description="Prune expired SQL Assistant audit logs.")
    parser.add_argument(
        "--retention-days",
        type=int,
        default=settings.audit_log_retention_days,
        help="Delete audit logs older than this many days.",
    )
    args = parser.parse_args(argv)

    with SessionLocal() as session:
        deleted_count = prune_audit_logs(session, retention_days=args.retention_days)

    print(
        json.dumps(
            {
                "deleted_count": deleted_count,
                "retention_days": args.retention_days,
            },
            sort_keys=True,
        )
    )
