import type { DatabaseTableMetadata } from "../types";

/**
 * Return the name a table is addressed by: `schema.table` outside the
 * connection's default schema, the bare name inside it (where `schema_name` is
 * null or absent). Mirrors the backend helper of the same name so the UI labels
 * tables exactly the way SQL, policy rules, and the API do.
 */
export function qualifiedTableName(table: DatabaseTableMetadata): string {
  return table.schema_name ? `${table.schema_name}.${table.name}` : table.name;
}
