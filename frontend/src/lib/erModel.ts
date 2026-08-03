import type { DatabaseSchemaMetadata } from "../types";
import { qualifiedTableName } from "./schemaMetadata";

// Plain, framework-agnostic ER shapes so this module stays pure and unit-testable
// without importing React Flow. ErDiagram.tsx maps these onto React Flow nodes/edges.
export type ErColumn = {
  name: string;
  dataType: string;
  isNullable: boolean;
  isPrimaryKey: boolean;
  isForeignKey: boolean;
};

export type ErNode = {
  // Qualified ("sales.customer") outside the default schema, bare inside it, so
  // two same-named tables in different schemas stay two distinct nodes.
  id: string;
  table: string;
  schema: string | null;
  columns: ErColumn[];
  position: { x: number; y: number };
};

export type ErEdge = {
  id: string;
  source: string;
  target: string;
  sourceColumn: string;
  targetColumn: string;
};

export type ErModel = {
  nodes: ErNode[];
  edges: ErEdge[];
};

// Grid geometry for the initial (deterministic) placement. Generous spacing so
// tall tables don't overlap before the user drags them.
const COLUMN_GAP = 360;
const ROW_GAP = 400;

/**
 * For each node, the set of column names that take part in at least one
 * relationship (as the constrained/source column or the referenced/target
 * column). Only these columns need a React Flow handle — a wide table's many
 * non-key columns can render without one, which is the bulk of the handle count
 * on a large schema.
 */
export function connectedColumnsByNode(model: ErModel): Map<string, Set<string>> {
  const connected = new Map<string, Set<string>>();
  const add = (nodeId: string, column: string): void => {
    const existing = connected.get(nodeId);
    if (existing) {
      existing.add(column);
    } else {
      connected.set(nodeId, new Set([column]));
    }
  };
  for (const edge of model.edges) {
    add(edge.source, edge.sourceColumn);
    add(edge.target, edge.targetColumn);
  }
  return connected;
}

/**
 * Split a table's columns into the ones to render and a hidden remainder for
 * tables wide enough to hurt performance. Connected columns are always shown so
 * their edges keep a handle to attach to; unrelated columns fill the remaining
 * slots up to `cap`, and anything past that is collapsed behind an expand
 * affordance. Original column order is preserved. Tables at or under `cap`
 * columns are returned whole.
 */
export function collapseColumns(
  columns: ErColumn[],
  connected: Set<string>,
  cap: number,
): { visible: ErColumn[]; hiddenCount: number } {
  if (columns.length <= cap) {
    return { visible: columns, hiddenCount: 0 };
  }
  const keptNonConnected = new Set<string>();
  let budget = Math.max(0, cap - countConnected(columns, connected));
  for (const column of columns) {
    if (connected.has(column.name)) {
      continue;
    }
    if (budget > 0) {
      keptNonConnected.add(column.name);
      budget -= 1;
    }
  }
  const visible = columns.filter(
    (column) => connected.has(column.name) || keptNonConnected.has(column.name),
  );
  return { visible, hiddenCount: columns.length - visible.length };
}

function countConnected(columns: ErColumn[], connected: Set<string>): number {
  return columns.reduce((total, column) => (connected.has(column.name) ? total + 1 : total), 0);
}

/**
 * Deterministically place tables on a grid, sorted by name so the layout is
 * stable across reloads. Manual dragging overrides these positions afterward.
 */
export function computeLayout(tableNames: string[]): Map<string, { x: number; y: number }> {
  const ordered = [...tableNames].sort((a, b) => a.localeCompare(b));
  const columns = Math.max(1, Math.ceil(Math.sqrt(ordered.length)));
  const positions = new Map<string, { x: number; y: number }>();
  ordered.forEach((name, index) => {
    const column = index % columns;
    const row = Math.floor(index / columns);
    positions.set(name, { x: column * COLUMN_GAP, y: row * ROW_GAP });
  });
  return positions;
}

/**
 * Turn a discovered schema into ER nodes (tables with PK/FK-tagged columns) and
 * edges (one per foreign-key column pair). Cross-schema foreign keys resolve
 * through the referred schema the introspector reported, falling back to the
 * constraining table's own schema for a same-schema key. Foreign keys pointing
 * at a table that isn't in the schema are skipped defensively, as are pairs with
 * no resolvable target column.
 */
export function buildErModel(schema: DatabaseSchemaMetadata): ErModel {
  const tableNames = schema.tables.map(qualifiedTableName);
  const knownTables = new Set(tableNames);
  // Bare-name fallback for snapshots whose foreign keys predate schema
  // qualification; ambiguous bare names are left out rather than guessed.
  const bareNameCounts = new Map<string, number>();
  for (const table of schema.tables) {
    bareNameCounts.set(table.name, (bareNameCounts.get(table.name) ?? 0) + 1);
  }
  const uniqueBareNames = new Map(
    schema.tables
      .filter((table) => bareNameCounts.get(table.name) === 1)
      .map((table) => [table.name, qualifiedTableName(table)] as const),
  );
  const pkByTable = new Map(
    schema.tables.map((table) => [qualifiedTableName(table), table.primary_key_columns] as const),
  );
  const positions = computeLayout(tableNames);

  const nodes: ErNode[] = schema.tables.map((table) => {
    const id = qualifiedTableName(table);
    const primaryKeys = new Set(table.primary_key_columns);
    const foreignKeys = new Set(
      table.foreign_keys.flatMap((foreignKey) => foreignKey.constrained_columns),
    );
    return {
      id,
      table: table.name,
      schema: table.schema_name ?? null,
      position: positions.get(id) ?? { x: 0, y: 0 },
      columns: table.columns.map((column) => ({
        name: column.name,
        dataType: column.data_type,
        isNullable: column.is_nullable,
        isPrimaryKey: primaryKeys.has(column.name),
        isForeignKey: foreignKeys.has(column.name),
      })),
    };
  });

  const edges: ErEdge[] = [];
  const seen = new Set<string>();
  for (const table of schema.tables) {
    const source = qualifiedTableName(table);
    for (const foreignKey of table.foreign_keys) {
      if (foreignKey.referred_table === null) {
        continue;
      }
      const referredSchema = foreignKey.referred_schema ?? table.schema_name ?? null;
      const qualifiedTarget = referredSchema
        ? `${referredSchema}.${foreignKey.referred_table}`
        : foreignKey.referred_table;
      const target = knownTables.has(qualifiedTarget)
        ? qualifiedTarget
        : uniqueBareNames.get(foreignKey.referred_table);
      if (target === undefined) {
        continue;
      }
      foreignKey.constrained_columns.forEach((sourceColumn, index) => {
        const targetColumn =
          foreignKey.referred_columns[index] ??
          foreignKey.referred_columns[0] ??
          pkByTable.get(target)?.[0];
        if (targetColumn === undefined) {
          return;
        }
        const id = `${source}.${sourceColumn}->${target}.${targetColumn}`;
        if (seen.has(id)) {
          return;
        }
        seen.add(id);
        edges.push({ id, source, target, sourceColumn, targetColumn });
      });
    }
  }

  return { nodes, edges };
}
