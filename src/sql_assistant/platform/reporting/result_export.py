from __future__ import annotations

import csv
import io
import re

# A safe, human-readable default filename stem used when a report/question name
# does not yield any filesystem-friendly characters.
_DEFAULT_EXPORT_STEM = "report"
_FILENAME_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def _cell_text(value: object) -> str:
    """Render a result cell for CSV, treating SQL NULL as an empty field."""

    return "" if value is None else str(value)


def rows_to_csv(columns: list[str], rows: list[dict[str, object]]) -> str:
    """Serialize a result set to CSV text.

    The header is the column order as given; each row reads cells by column name
    so missing keys become empty fields. ``csv.writer`` handles quoting and
    escaping, and ``\\r\\n`` line terminators keep the output spreadsheet-safe.
    """

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(columns)
    for row in rows:
        writer.writerow([_cell_text(row.get(column)) for column in columns])
    return buffer.getvalue()


def csv_export_filename(name: str) -> str:
    """Build a filesystem-safe ``<name>.csv`` filename from a report/question."""

    stem = _FILENAME_SAFE.sub("-", name).strip("-._")
    if not stem:
        stem = _DEFAULT_EXPORT_STEM
    return f"{stem[:80]}.csv"
