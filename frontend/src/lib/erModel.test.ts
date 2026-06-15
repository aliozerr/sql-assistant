import { describe, expect, it } from "vitest";

import type { DatabaseSchemaMetadata, DatabaseTableMetadata } from "../types";
import { buildErModel, computeLayout } from "./erModel";

function table(overrides: Partial<DatabaseTableMetadata> & { name: string }): DatabaseTableMetadata {
  return {
    columns: [],
    primary_key_columns: [],
    foreign_keys: [],
    indexes: [],
    ...overrides,
  };
}

function schema(tables: DatabaseTableMetadata[]): DatabaseSchemaMetadata {
  return { tables, snapshot_source: "snapshot", schema_hash: "hash" };
}

const sample = schema([
  table({
    name: "customer",
    columns: [
      { name: "customer_id", data_type: "integer", is_nullable: false, default: null },
      { name: "address_id", data_type: "integer", is_nullable: false, default: null },
      { name: "name", data_type: "text", is_nullable: true, default: null },
    ],
    primary_key_columns: ["customer_id"],
    foreign_keys: [
      { constrained_columns: ["address_id"], referred_table: "address", referred_columns: ["address_id"] },
      // Dangling FK: referred table not in the schema -> must be skipped.
      { constrained_columns: ["region_id"], referred_table: "region", referred_columns: ["region_id"] },
    ],
  }),
  table({
    name: "address",
    columns: [{ name: "address_id", data_type: "integer", is_nullable: false, default: null }],
    primary_key_columns: ["address_id"],
  }),
]);

describe("buildErModel", () => {
  it("creates one node per table", () => {
    const model = buildErModel(sample);
    expect(model.nodes.map((node) => node.id).sort()).toEqual(["address", "customer"]);
  });

  it("flags primary-key and foreign-key columns", () => {
    const customer = buildErModel(sample).nodes.find((node) => node.id === "customer");
    const byName = new Map(customer?.columns.map((column) => [column.name, column]));
    expect(byName.get("customer_id")?.isPrimaryKey).toBe(true);
    expect(byName.get("customer_id")?.isForeignKey).toBe(false);
    expect(byName.get("address_id")?.isForeignKey).toBe(true);
    expect(byName.get("address_id")?.isPrimaryKey).toBe(false);
    expect(byName.get("name")?.isPrimaryKey).toBe(false);
  });

  it("builds an edge for a resolvable foreign key", () => {
    const edges = buildErModel(sample).edges;
    expect(edges).toHaveLength(1);
    expect(edges[0]).toMatchObject({
      source: "customer",
      target: "address",
      sourceColumn: "address_id",
      targetColumn: "address_id",
    });
  });

  it("skips foreign keys whose referred table is absent", () => {
    const edges = buildErModel(sample).edges;
    expect(edges.some((edge) => edge.target === "region")).toBe(false);
  });

  it("assigns deterministic, stable positions", () => {
    const first = buildErModel(sample).nodes.find((node) => node.id === "address");
    const second = buildErModel(sample).nodes.find((node) => node.id === "address");
    expect(first?.position).toEqual(second?.position);
  });
});

describe("computeLayout", () => {
  it("places every table without collisions on a grid", () => {
    const positions = computeLayout(["c", "a", "b", "d"]);
    const keys = new Set(positions.values());
    expect(positions.size).toBe(4);
    // 4 distinct coordinates.
    expect(new Set([...positions.values()].map((p) => `${p.x},${p.y}`)).size).toBe(4);
    expect(keys.size).toBe(4);
  });
});
