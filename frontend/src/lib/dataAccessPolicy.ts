import type {
  DataAccessPolicyRule,
  DataAccessPolicyRuleType,
  DatabaseSchemaMetadata,
} from "../types";
import { qualifiedTableName } from "./schemaMetadata";

export type PolicyRuleDraft = {
  ruleType: DataAccessPolicyRuleType;
  tableName: string;
  columnName: string;
};

/**
 * Mirror of the backend's identifier normalization so previews and duplicate
 * checks agree with what the API will store (trimmed, unquoted, lowercase).
 * A rule may be schema-qualified, so each dotted part is normalized on its own
 * and empty parts are dropped.
 */
export function normalizePolicyIdentifier(name: string): string {
  return name
    .split(".")
    .map((part) => part.trim().replace(/^"+|"+$/g, "").trim().toLowerCase())
    .filter((part) => part.length > 0)
    .join(".");
}

/**
 * Validate an add-rule form draft, returning a message to show the admin or
 * null when the draft can be submitted. Mirrors the API's own validation so
 * obvious mistakes never leave the form.
 */
export function validatePolicyRuleDraft(draft: PolicyRuleDraft): string | null {
  if (!normalizePolicyIdentifier(draft.tableName)) {
    return "Enter a table name.";
  }
  if (normalizePolicyIdentifier(draft.tableName).split(".").length > 2) {
    return "Use either 'table' or 'schema.table'.";
  }
  if (draft.ruleType === "deny_column" && !normalizePolicyIdentifier(draft.columnName)) {
    return "Enter a column name for a column rule.";
  }
  return null;
}

/** Short badge label for a rule's type. */
export function policyRuleTypeLabel(ruleType: DataAccessPolicyRuleType): string {
  return ruleType === "deny_table" ? "Table" : "Column";
}

/** The blocked identifier a rule targets, e.g. "orders" or "orders.country". */
export function formatPolicyRuleTarget(rule: DataAccessPolicyRule): string {
  return rule.column_name ? `${rule.table_name}.${rule.column_name}` : rule.table_name;
}

/** Short summary of a connection's policy state for the card header. */
export function describePolicyRuleCount(ruleCount: number): string {
  if (ruleCount === 0) {
    return "No rules";
  }
  return ruleCount === 1 ? "1 rule" : `${ruleCount} rules`;
}

/**
 * Table name suggestions from a loaded schema snapshot, for a datalist. Tables
 * outside the default schema are suggested qualified, which is the form that
 * denies exactly that one table; typing the bare name still works and denies
 * that table name in every schema.
 */
export function policyTableSuggestions(schema: DatabaseSchemaMetadata | null): string[] {
  if (schema === null) {
    return [];
  }
  return schema.tables.map(qualifiedTableName);
}

/**
 * Column name suggestions for the drafted table, for a datalist. The table is
 * matched with normalized identifiers so a half-typed quoted or mixed-case
 * name still finds its columns.
 */
export function policyColumnSuggestions(
  schema: DatabaseSchemaMetadata | null,
  tableName: string,
): string[] {
  if (schema === null) {
    return [];
  }
  const normalizedTable = normalizePolicyIdentifier(tableName);
  if (!normalizedTable) {
    return [];
  }
  // A bare draft can name the table in several schemas, so its suggestions are
  // the union of those tables' columns — exactly the set the rule would deny.
  const matches = schema.tables.filter(
    (candidate) =>
      normalizePolicyIdentifier(qualifiedTableName(candidate)) === normalizedTable ||
      normalizePolicyIdentifier(candidate.name) === normalizedTable,
  );
  const columnNames: string[] = [];
  for (const match of matches) {
    for (const column of match.columns) {
      if (!columnNames.includes(column.name)) {
        columnNames.push(column.name);
      }
    }
  }
  return columnNames;
}
