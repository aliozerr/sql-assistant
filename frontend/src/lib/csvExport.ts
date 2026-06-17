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

function escapeField(value: string): string {
  if (/[",\r\n]/.test(value)) {
    return `"${value.replace(/"/g, '""')}"`;
  }
  return value;
}

export function buildCsv(columns: string[], rows: Record<string, unknown>[]): string {
  const lines = [columns.map(escapeField).join(",")];
  for (const row of rows) {
    lines.push(columns.map((column) => escapeField(cellText(row[column]))).join(","));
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
