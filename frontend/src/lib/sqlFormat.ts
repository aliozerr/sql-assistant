import { format as formatSql } from "sql-formatter";

/**
 * Pretty-print SQL for display so it reads as formatted SQL regardless of
 * whether the model returned it on one line or already indented. The standard
 * "sql" dialect handles the connected databases (incl. SQLite backtick
 * identifiers); fall back to the raw text if formatting ever throws.
 */
export function formatSqlForDisplay(sql: string): string {
  try {
    return formatSql(sql, { language: "sql", keywordCase: "upper" });
  } catch {
    return sql;
  }
}
