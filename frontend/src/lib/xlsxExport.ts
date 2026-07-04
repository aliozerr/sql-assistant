// Client-side XLSX export for result tables. The rows are already loaded in
// the browser, so exporting needs no backend round-trip. The `write-excel-file`
// package is lazy-loaded (dynamic import) from the download handler so it
// ships in its own chunk instead of growing the main bundle.

function cellText(value: unknown): string {
  if (value === null || value === undefined) {
    return "";
  }
  if (typeof value === "object") {
    return JSON.stringify(value);
  }
  return String(value);
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

// A column is treated as numeric only when every non-empty value in it is a
// finite number. Anything else (mixed types, dates, plain text) falls back to
// a string column so the export stays simple and deterministic.
function isNumericColumn(column: string, rows: Record<string, unknown>[]): boolean {
  let sawNumber = false;
  for (const row of rows) {
    const value = row[column];
    if (value === null || value === undefined) {
      continue;
    }
    if (!isFiniteNumber(value)) {
      return false;
    }
    sawNumber = true;
  }
  return sawNumber;
}

export type XlsxCellValue = string | number | null;

export function buildXlsxRows(
  columns: string[],
  rows: Record<string, unknown>[],
): XlsxCellValue[][] {
  const numericColumns = new Set(columns.filter((column) => isNumericColumn(column, rows)));

  const sheetRows: XlsxCellValue[][] = [columns.slice()];
  for (const row of rows) {
    sheetRows.push(
      columns.map((column) => {
        const value = row[column];
        if (value === null || value === undefined) {
          return null;
        }
        if (numericColumns.has(column)) {
          return value as number;
        }
        return cellText(value);
      }),
    );
  }
  return sheetRows;
}

const FILENAME_SAFE = /[^A-Za-z0-9._-]+/g;

export function xlsxFilename(name: string): string {
  const stem = name.replace(FILENAME_SAFE, "-").replace(/^[-._]+|[-._]+$/g, "");
  return `${(stem || "report").slice(0, 80)}.xlsx`;
}

export async function downloadXlsx(
  name: string,
  columns: string[],
  rows: Record<string, unknown>[],
): Promise<void> {
  const { default: writeXlsxFile } = await import("write-excel-file/browser");
  await writeXlsxFile(buildXlsxRows(columns, rows)).toFile(xlsxFilename(name));
}
