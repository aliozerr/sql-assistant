from __future__ import annotations

import csv
import io
import re

# A safe, human-readable default filename stem used when a report/question name
# does not yield any filesystem-friendly characters.
_DEFAULT_EXPORT_STEM = "report"
_FILENAME_SAFE = re.compile(r"[^A-Za-z0-9._-]+")

# Excel and Google Sheets evaluate a cell that opens with one of these as a
# formula, so a value read out of a user database could run `=cmd|...` or
# exfiltrate the sheet via `=IMPORTXML(...)` when someone opens the export.
_FORMULA_TRIGGERS = frozenset({"=", "+", "-", "@"})
# A leading tab or carriage return is stripped by the spreadsheet before it
# parses the cell, so it hides a trigger from a naive first-character check.
_LEADING_CONTROL_CHARACTERS = frozenset({"\t", "\r"})
# A value that is entirely a number is data, not a formula: `-42` and `+1.5e3`
# must survive the export unchanged rather than turn into text.
_PLAIN_NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?")


def _needs_formula_guard(value: str) -> bool:
    """Return whether a cell would be parsed as a formula by a spreadsheet."""

    if not value:
        return False
    if value[0] in _LEADING_CONTROL_CHARACTERS:
        return True
    leading_trimmed = value.lstrip()
    if not leading_trimmed or leading_trimmed[0] not in _FORMULA_TRIGGERS:
        return False
    return _PLAIN_NUMBER.fullmatch(leading_trimmed) is None


def formula_safe_cell(value: str) -> str:
    """Prefix a formula-triggering cell with an apostrophe.

    The apostrophe is the standard spreadsheet escape: Excel and Sheets consume
    it and render the rest as literal text. Negative and signed numbers are left
    alone so numeric columns stay numeric.
    """

    return f"'{value}" if _needs_formula_guard(value) else value


def _cell_text(value: object) -> str:
    """Render a result cell for CSV, treating SQL NULL as an empty field."""

    return "" if value is None else formula_safe_cell(str(value))


def rows_to_csv(columns: list[str], rows: list[dict[str, object]]) -> str:
    """Serialize a result set to CSV text.

    The header is the column order as given; each row reads cells by column name
    so missing keys become empty fields. ``csv.writer`` handles quoting and
    escaping, and ``\\r\\n`` line terminators keep the output spreadsheet-safe.
    Header and body cells are both formula-guarded, because a column name comes
    from the user's database just like a value does.
    """

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([formula_safe_cell(column) for column in columns])
    for row in rows:
        writer.writerow([_cell_text(row.get(column)) for column in columns])
    return buffer.getvalue()


def csv_export_filename(name: str) -> str:
    """Build a filesystem-safe ``<name>.csv`` filename from a report/question."""

    stem = _FILENAME_SAFE.sub("-", name).strip("-._")
    if not stem:
        stem = _DEFAULT_EXPORT_STEM
    return f"{stem[:80]}.csv"
