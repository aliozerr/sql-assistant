// Client-side CSV export for result tables. The rows are already loaded in the
// browser, so exporting needs no backend round-trip. Output is RFC 4180-style
// (CRLF line endings, quote-escaped fields) so spreadsheets open it cleanly.

function cellText(value: unknown): string {
  if (value === null || value === undefined) {
    return "";
  }
  if (typeof value === "object") {
    return JSON.stringify(value);
  }
  return String(value);
}

// Excel and Google Sheets evaluate a cell that opens with one of these as a
// formula, so a value read out of a user database could run `=cmd|...` or
// exfiltrate the sheet via `=IMPORTXML(...)` when someone opens the export. A
// leading tab or carriage return is stripped before the cell is parsed, so it
// hides a trigger from a naive first-character check.
const FORMULA_TRIGGERS = new Set(["=", "+", "-", "@"]);
const LEADING_CONTROL_CHARACTERS = new Set(["\t", "\r"]);
// A value that is entirely a number is data, not a formula: `-42` and `+1.5e3`
// must survive the export unchanged rather than turn into text.
const PLAIN_NUMBER = /^[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?$/;

function needsFormulaGuard(value: string): boolean {
  if (value === "") {
    return false;
  }
  if (LEADING_CONTROL_CHARACTERS.has(value[0])) {
    return true;
  }
  const leadingTrimmed = value.replace(/^\s+/, "");
  if (leadingTrimmed === "" || !FORMULA_TRIGGERS.has(leadingTrimmed[0])) {
    return false;
  }
  return !PLAIN_NUMBER.test(leadingTrimmed);
}

// The apostrophe is the standard spreadsheet escape: Excel and Sheets consume
// it and render the rest as literal text. Kept in step with the backend rule in
// `platform/reporting/result_export.py`, which guards scheduled-report CSVs.
export function formulaSafeCell(value: string): string {
  return needsFormulaGuard(value) ? `'${value}` : value;
}

function escapeField(value: string): string {
  if (/[",\r\n]/.test(value)) {
    return `"${value.replace(/"/g, '""')}"`;
  }
  return value;
}

function encodeField(value: string): string {
  return escapeField(formulaSafeCell(value));
}

export function buildCsv(columns: string[], rows: Record<string, unknown>[]): string {
  // Header cells are guarded too: a column name comes from the user's database
  // just like a value does.
  const lines = [columns.map(encodeField).join(",")];
  for (const row of rows) {
    lines.push(columns.map((column) => encodeField(cellText(row[column]))).join(","));
  }
  return lines.join("\r\n");
}

const FILENAME_SAFE = /[^A-Za-z0-9._-]+/g;

export function csvFilename(name: string): string {
  const stem = name.replace(FILENAME_SAFE, "-").replace(/^[-._]+|[-._]+$/g, "");
  return `${(stem || "report").slice(0, 80)}.csv`;
}

export function downloadCsv(
  name: string,
  columns: string[],
  rows: Record<string, unknown>[],
): void {
  // Prefix a BOM so Excel detects UTF-8 and renders non-ASCII correctly.
  const blob = new Blob([`﻿${buildCsv(columns, rows)}`], {
    type: "text/csv;charset=utf-8",
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = csvFilename(name);
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export async function copyCsv(
  columns: string[],
  rows: Record<string, unknown>[],
): Promise<void> {
  await navigator.clipboard.writeText(buildCsv(columns, rows));
}
