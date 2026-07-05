import type {
  DataAccessPolicyRule,
  DataAccessPolicyRuleType,
  DatabaseSchemaMetadata,
} from "../types";

export type PolicyRuleDraft = {
  ruleType: DataAccessPolicyRuleType;
  tableName: string;
  columnName: string;
};

/**
 * Mirror of the backend's identifier normalization so previews and duplicate
 * checks agree with what the API will store (trimmed, unquoted, lowercase).
 */
export function normalizePolicyIdentifier(name: string): string {
  return name.trim().replace(/^"+|"+$/g, "").toLowerCase();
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

/** Table name suggestions from a loaded schema snapshot, for a datalist. */
export function policyTableSuggestions(schema: DatabaseSchemaMetadata | null): string[] {
  if (schema === null) {
    return [];
  }
  return schema.tables.map((table) => table.name);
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
  const table = schema.tables.find(
    (candidate) => normalizePolicyIdentifier(candidate.name) === normalizedTable,
  );
  return table ? table.columns.map((column) => column.name) : [];
}
