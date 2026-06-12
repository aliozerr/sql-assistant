from __future__ import annotations

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


def _script_directory() -> ScriptDirectory:
    repo_root = Path(__file__).resolve().parent.parent
    config = Config()
    config.set_main_option("script_location", str(repo_root / "migrations"))
    return ScriptDirectory.from_config(config)


def test_migrations_form_a_single_linear_chain() -> None:
    # Revision ids intentionally differ from filenames (e.g. file
    # 0023_evaluation_run_idempotency.py has revision id "0023_eval_run_idem"),
    # which makes a wrong `down_revision` easy to introduce. Building the script
    # directory resolves every down_revision, so a dangling reference (such as a
    # filename used instead of a revision id) fails here, and we assert the chain
    # stays single-headed and linear (no accidental branch/merge).
    script = _script_directory()

    heads = script.get_heads()
    assert len(heads) == 1, f"Expected exactly one migration head, found: {heads}"

    for revision in script.walk_revisions():
        down_revision = revision.down_revision
        assert down_revision is None or isinstance(down_revision, str), (
            f"Revision {revision.revision} branches/merges via down_revision={down_revision!r}; "
            "the migration history is expected to be linear."
        )
