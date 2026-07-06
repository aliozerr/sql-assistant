from __future__ import annotations

from sql_assistant.platform.reporting.result_export import csv_export_filename, rows_to_csv


def test_rows_to_csv_quotes_special_characters() -> None:
    csv_text = rows_to_csv(
        ["name", "note"],
        [{"name": "Ada, Lovelace", "note": 'say "hi"\nthere'}],
    )

    lines = csv_text.splitlines()
    assert lines[0] == "name,note"
    assert lines[1] == '"Ada, Lovelace","say ""hi""'
    # The embedded newline keeps the quoted field spanning two lines.
    assert lines[2] == 'there"'


def test_rows_to_csv_renders_null_and_missing_as_empty() -> None:
    csv_text = rows_to_csv(
        ["a", "b", "c"],
        [{"a": None, "b": 0}],
    )

    assert csv_text.splitlines()[1] == ",0,"


def test_csv_export_filename_is_filesystem_safe() -> None:
    assert csv_export_filename("Top customers / 2026") == "Top-customers-2026.csv"
    assert csv_export_filename("***") == "report.csv"
    assert csv_export_filename("") == "report.csv"
