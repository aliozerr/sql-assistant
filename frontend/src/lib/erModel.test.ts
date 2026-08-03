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

// Multi-schema fixture: two schemas own a `customer` table, `sales.orders` has a
// cross-schema FK into `person.customer`, and one table sits in the default
// schema with no qualifier at all.
const multiSchema = schema([
  table({
    name: "customer",
    schema_name: "sales",
    columns: [{ name: "customer_id", data_type: "integer", is_nullable: false, default: null }],
    primary_key_columns: ["customer_id"],
  }),
  table({
    name: "customer",
    schema_name: "person",
    columns: [{ name: "customer_id", data_type: "integer", is_nullable: false, default: null }],
    primary_key_columns: ["customer_id"],
  }),
  table({
    name: "orders",
    schema_name: "sales",
    columns: [
      { name: "order_id", data_type: "integer", is_nullable: false, default: null },
      { name: "customer_id", data_type: "integer", is_nullable: false, default: null },
      { name: "region_id", data_type: "integer", is_nullable: true, default: null },
    ],
    primary_key_columns: ["order_id"],
    foreign_keys: [
      {
        constrained_columns: ["customer_id"],
        referred_schema: "person",
        referred_table: "customer",
        referred_columns: ["customer_id"],
      },
      // Dangling cross-schema FK: the `geo` schema was not discovered.
      {
        constrained_columns: ["region_id"],
        referred_schema: "geo",
        referred_table: "region",
        referred_columns: ["region_id"],
      },
    ],
  }),
  table({
    name: "audit",
    columns: [{ name: "id", data_type: "integer", is_nullable: false, default: null }],
  }),
]);

describe("buildErModel across schemas", () => {
  it("gives every table a qualified node id, keeping default-schema tables bare", () => {
    const model = buildErModel(multiSchema);
    expect(model.nodes.map((node) => node.id).sort()).toEqual([
      "audit",
      "person.customer",
      "sales.customer",
      "sales.orders",
    ]);
  });

  it("exposes the schema separately from the table name for labelling", () => {
    const nodes = new Map(buildErModel(multiSchema).nodes.map((node) => [node.id, node]));
    expect(nodes.get("sales.customer")).toMatchObject({ table: "customer", schema: "sales" });
    expect(nodes.get("audit")).toMatchObject({ table: "audit", schema: null });
  });

  it("resolves a cross-schema foreign key to the referred schema's table", () => {
    const edges = buildErModel(multiSchema).edges;
    expect(edges).toHaveLength(1);
    expect(edges[0]).toMatchObject({
      source: "sales.orders",
      target: "person.customer",
      sourceColumn: "customer_id",
      targetColumn: "customer_id",
    });
  });

  it("skips a foreign key into a schema that was not discovered", () => {
    const edges = buildErModel(multiSchema).edges;
    expect(edges.some((edge) => edge.target.includes("region"))).toBe(false);
  });

  it("falls back to a same-schema target when the foreign key omits its schema", () => {
    const model = buildErModel(
      schema([
        table({
          name: "orders",
          schema_name: "sales",
          columns: [
            { name: "customer_id", data_type: "integer", is_nullable: false, default: null },
          ],
          foreign_keys: [
            {
              constrained_columns: ["customer_id"],
              referred_table: "customer",
              referred_columns: ["customer_id"],
            },
          ],
        }),
        table({
          name: "customer",
          schema_name: "sales",
          columns: [
            { name: "customer_id", data_type: "integer", is_nullable: false, default: null },
          ],
          primary_key_columns: ["customer_id"],
        }),
      ]),
    );
    expect(model.edges[0]).toMatchObject({ source: "sales.orders", target: "sales.customer" });
  });
});
