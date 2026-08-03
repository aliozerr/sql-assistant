import type {
  DatabaseRoutinesMetadata,
  DatabaseSchemaMetadata,
  DatabaseTableMetadata,
} from "./types";
import { qualifiedTableName } from "./lib/schemaMetadata";

/**
 * Group tables by schema in discovery order. Returns a single unlabeled group
 * for a single-schema database so those panels look exactly as they always did.
 */
function groupTablesBySchema(
  tables: DatabaseTableMetadata[],
): { schema: string | null; tables: DatabaseTableMetadata[] }[] {
  const groups: { schema: string | null; tables: DatabaseTableMetadata[] }[] = [];
  for (const table of tables) {
    const schema = table.schema_name ?? null;
    const current = groups.find((group) => group.schema === schema);
    if (current === undefined) {
      groups.push({ schema, tables: [table] });
    } else {
      current.tables.push(table);
    }
  }
  return groups;
}

function SnapshotMeta({ hash, source }: { hash: string | null; source: string | null }) {
  if (!source && !hash) {
    return null;
  }

  return (
    <p className="metadata-snapshot-meta">
      <span>{source === "snapshot" ? "Cached snapshot" : "Fresh snapshot"}</span>
      {hash ? <strong>{hash.slice(0, 12)}</strong> : null}
    </p>
  );
}

export function SchemaPanel({ schema }: { schema: DatabaseSchemaMetadata | null }) {
  if (schema === null) {
    return (
      <article className="metadata-card">
        <div className="metadata-card-header">
          <div>
            <p className="eyebrow">Schema</p>
            <h3>Tables and columns</h3>
          </div>
        </div>
        <p className="empty-state">Run discovery to inspect tables and columns.</p>
      </article>
    );
  }

  if (schema.tables.length === 0) {
    return (
      <article className="metadata-card">
        <div className="metadata-card-header">
          <div>
            <p className="eyebrow">Schema</p>
            <h3>Tables and columns</h3>
          </div>
          <span>0 tables</span>
        </div>
        <SnapshotMeta hash={schema.schema_hash} source={schema.snapshot_source} />
        <p className="empty-state">No tables were discovered.</p>
      </article>
    );
  }

  const groups = groupTablesBySchema(schema.tables);
  const showSchemaHeadings = groups.length > 1 || groups[0]?.schema !== null;

  return (
    <article className="metadata-card">
      <div className="metadata-card-header">
        <div>
          <p className="eyebrow">Schema</p>
          <h3>Tables and columns</h3>
        </div>
        <span>
          {schema.tables.length} tables
          {showSchemaHeadings ? ` · ${groups.length} schemas` : ""}
        </span>
      </div>
      <SnapshotMeta hash={schema.schema_hash} source={schema.snapshot_source} />
      <div className="schema-list">
        {groups.map((group) => (
          <div className="schema-group" key={group.schema ?? "__default__"}>
            {showSchemaHeadings ? (
              <p className="schema-group-label">{group.schema ?? "default schema"}</p>
            ) : null}
            {group.tables.map((table) => (
              <details key={qualifiedTableName(table)} open={schema.tables.length === 1}>
                <summary>
                  <strong>{table.name}</strong>
                  <span>{table.columns.length} columns</span>
                </summary>
                <div className="column-list">
                  {table.columns.map((column) => (
                    <div key={column.name}>
                      <strong>{column.name}</strong>
                      <span>
                        {column.data_type}
                        {column.is_nullable ? "" : " not null"}
                      </span>
                    </div>
                  ))}
                </div>
              </details>
            ))}
          </div>
        ))}
      </div>
    </article>
  );
}

export function RoutinesPanel({ routines }: { routines: DatabaseRoutinesMetadata | null }) {
  if (routines === null) {
    return (
      <article className="metadata-card">
        <div className="metadata-card-header">
          <div>
            <p className="eyebrow">Routines</p>
            <h3>Stored routines</h3>
          </div>
        </div>
        <p className="empty-state">Run discovery to inspect procedures and functions.</p>
      </article>
    );
  }

  if (routines.routines.length === 0) {
    return (
      <article className="metadata-card">
        <div className="metadata-card-header">
          <div>
            <p className="eyebrow">Routines</p>
            <h3>Stored routines</h3>
          </div>
          <span>0 routines</span>
        </div>
        <SnapshotMeta hash={routines.routine_hash} source={routines.snapshot_source} />
        <p className="empty-state">No routines were discovered.</p>
      </article>
    );
  }

  return (
    <article className="metadata-card">
      <div className="metadata-card-header">
        <div>
          <p className="eyebrow">Routines</p>
          <h3>Stored routines</h3>
        </div>
        <span>{routines.routines.length} routines</span>
      </div>
      <SnapshotMeta hash={routines.routine_hash} source={routines.snapshot_source} />
      <div className="routine-list">
        {routines.routines.map((routine) => (
          <div key={`${routine.schema_name ?? "default"}.${routine.name}`}>
            <strong>{routine.name}</strong>
            <span>
              {routine.routine_type}
              {routine.parameters.length > 0 ? ` · ${routine.parameters.length} params` : ""}
            </span>
          </div>
        ))}
      </div>
    </article>
  );
}
