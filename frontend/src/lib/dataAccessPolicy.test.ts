import { describe, expect, it } from "vitest";

import {
  describePolicyRuleCount,
  formatPolicyRuleTarget,
  normalizePolicyIdentifier,
  policyColumnSuggestions,
  policyRuleTypeLabel,
  policyTableSuggestions,
  validatePolicyRuleDraft,
} from "./dataAccessPolicy";
import type { DataAccessPolicyRule, DatabaseSchemaMetadata } from "../types";

function makeRule(overrides: Partial<DataAccessPolicyRule>): DataAccessPolicyRule {
  return {
    id: "rule-1",
    rule_type: "deny_table",
    table_name: "salaries",
    column_name: "",
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function makeSchema(): DatabaseSchemaMetadata {
  return {
    tables: [
      {
        name: "Orders",
        columns: [
          { name: "id", data_type: "INTEGER", is_nullable: false, default: null },
          { name: "country", data_type: "TEXT", is_nullable: false, default: null },
        ],
        primary_key_columns: ["id"],
        foreign_keys: [],
        indexes: [],
      },
      {
        name: "employees",
        columns: [{ name: "ssn", data_type: "TEXT", is_nullable: true, default: null }],
        primary_key_columns: [],
        foreign_keys: [],
        indexes: [],
      },
    ],
    snapshot_source: "snapshot",
    schema_hash: "hash-1",
  };
}

describe("normalizePolicyIdentifier", () => {
  it("lowercases and trims like the backend", () => {
    expect(normalizePolicyIdentifier("  Orders ")).toBe("orders");
  });

  it("strips surrounding double quotes", () => {
    expect(normalizePolicyIdentifier('"Employees"')).toBe("employees");
  });

  it("normalizes whitespace-only input to an empty string", () => {
    expect(normalizePolicyIdentifier("   ")).toBe("");
  });
});

describe("validatePolicyRuleDraft", () => {
  it("accepts a complete table rule", () => {
    expect(
      validatePolicyRuleDraft({ ruleType: "deny_table", tableName: "salaries", columnName: "" }),
    ).toBeNull();
  });

  it("accepts a complete column rule", () => {
    expect(
      validatePolicyRuleDraft({
        ruleType: "deny_column",
        tableName: "employees",
        columnName: "ssn",
      }),
    ).toBeNull();
  });

  it("rejects a blank table name", () => {
    expect(
      validatePolicyRuleDraft({ ruleType: "deny_table", tableName: "  ", columnName: "" }),
    ).toBe("Enter a table name.");
  });

  it("rejects a column rule without a column", () => {
    expect(
      validatePolicyRuleDraft({
        ruleType: "deny_column",
        tableName: "employees",
        columnName: " ",
      }),
    ).toBe("Enter a column name for a column rule.");
  });

  it("ignores a stale column draft on a table rule", () => {
    expect(
      validatePolicyRuleDraft({ ruleType: "deny_table", tableName: "salaries", columnName: "x" }),
    ).toBeNull();
  });
});

describe("policyRuleTypeLabel", () => {
  it("labels both rule types", () => {
    expect(policyRuleTypeLabel("deny_table")).toBe("Table");
    expect(policyRuleTypeLabel("deny_column")).toBe("Column");
  });
});

describe("formatPolicyRuleTarget", () => {
  it("renders a table rule as the bare table name", () => {
    expect(formatPolicyRuleTarget(makeRule({}))).toBe("salaries");
  });

  it("renders a column rule as table.column", () => {
    expect(
      formatPolicyRuleTarget(
        makeRule({ rule_type: "deny_column", table_name: "employees", column_name: "ssn" }),
      ),
    ).toBe("employees.ssn");
  });
});

describe("describePolicyRuleCount", () => {
  it("summarizes rule counts", () => {
    expect(describePolicyRuleCount(0)).toBe("No rules");
    expect(describePolicyRuleCount(1)).toBe("1 rule");
    expect(describePolicyRuleCount(3)).toBe("3 rules");
  });
});

describe("policyTableSuggestions", () => {
  it("lists the schema's table names", () => {
    expect(policyTableSuggestions(makeSchema())).toEqual(["Orders", "employees"]);
  });

  it("returns nothing without a loaded schema", () => {
    expect(policyTableSuggestions(null)).toEqual([]);
  });
});

describe("policyColumnSuggestions", () => {
  it("lists columns of the drafted table, matching case-insensitively", () => {
    expect(policyColumnSuggestions(makeSchema(), " orders ")).toEqual(["id", "country"]);
  });

  it("returns nothing for unknown or blank tables", () => {
    expect(policyColumnSuggestions(makeSchema(), "missing")).toEqual([]);
    expect(policyColumnSuggestions(makeSchema(), "")).toEqual([]);
    expect(policyColumnSuggestions(null, "orders")).toEqual([]);
  });
});
