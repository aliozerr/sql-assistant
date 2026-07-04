import { useState } from "react";
import type { ReactNode } from "react";

import { copyCsv, downloadCsv } from "./lib/csvExport";
import { downloadXlsx } from "./lib/xlsxExport";

type ResultExportActionsProps = {
  name: string;
  columns: string[];
  rows: Record<string, unknown>[];
};

// Download / copy buttons for a result table. The rows are already in the
// browser, so both actions are client-side with no backend round-trip.
export function ResultExportActions({
  name,
  columns,
  rows,
}: ResultExportActionsProps): ReactNode {
  const [copied, setCopied] = useState(false);

  if (columns.length === 0 || rows.length === 0) {
    return null;
  }

  const handleCopy = async (): Promise<void> => {
    try {
      await copyCsv(columns, rows);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };

  const handleXlsxDownload = (): void => {
    void downloadXlsx(name, columns, rows).catch(() => {
      // Nothing useful to recover into; the click simply produces no file.
    });
  };

  return (
    <div className="result-export-actions" aria-label="Export results">
      <button
        type="button"
        className="result-export-button"
        onClick={() => downloadCsv(name, columns, rows)}
      >
        Download CSV
      </button>
      <button type="button" className="result-export-button" onClick={handleXlsxDownload}>
        Download XLSX
      </button>
      <button type="button" className="result-export-button" onClick={handleCopy}>
        {copied ? "Copied" : "Copy"}
      </button>
    </div>
  );
}
