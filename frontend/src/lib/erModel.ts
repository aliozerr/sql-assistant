import type { DatabaseSchemaMetadata } from "../types";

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
  id: string;
  table: string;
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
 * edges (one per foreign-key column pair). Foreign keys pointing at a table that
 * isn't in the schema are skipped defensively, as are pairs with no resolvable
 * target column.
 */
export function buildErModel(schema: DatabaseSchemaMetadata): ErModel {
  const tableNames = schema.tables.map((table) => table.name);
  const knownTables = new Set(tableNames);
  const pkByTable = new Map(
    schema.tables.map((table) => [table.name, table.primary_key_columns] as const),
  );
  const positions = computeLayout(tableNames);

  const nodes: ErNode[] = schema.tables.map((table) => {
    const primaryKeys = new Set(table.primary_key_columns);
    const foreignKeys = new Set(
      table.foreign_keys.flatMap((foreignKey) => foreignKey.constrained_columns),
    );
    return {
      id: table.name,
      table: table.name,
      position: positions.get(table.name) ?? { x: 0, y: 0 },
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
    for (const foreignKey of table.foreign_keys) {
      const target = foreignKey.referred_table;
      if (target === null || !knownTables.has(target)) {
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
        const id = `${table.name}.${sourceColumn}->${target}.${targetColumn}`;
        if (seen.has(id)) {
          return;
        }
        seen.add(id);
        edges.push({ id, source: table.name, target, sourceColumn, targetColumn });
      });
    }
  }

  return { nodes, edges };
}
