import { Database, Network, Table } from "lucide-react";
import { Suspense, lazy } from "react";

import { FormError } from "../FormError";
import { RoutinesPanel, SchemaPanel } from "../MetadataPanels";
import type { DatabaseConnection } from "../types";
import { AccessNotice } from "./AccessNotice";
import type { MetadataModel } from "./useMetadata";

// Lazy-loaded so React Flow (and its CSS) only ship when the ER diagram is opened.
const LazyErDiagram = lazy(() =>
  import("../ErDiagram").then((module) => ({ default: module.ErDiagram })),
);

export function MetadataSection({
  model,
  databaseConnections,
  canManageSelectedWorkspace,
}: {
  model: MetadataModel;
  databaseConnections: DatabaseConnection[];
  canManageSelectedWorkspace: boolean;
}) {
  const {
    metadataView,
    setMetadataView,
    metadataError,
    setMetadataError,
    isDiscoveringMetadata,
    databaseSchema,
    databaseRoutines,
    metadataConnectionId,
    setMetadataConnectionId,
    setDatabaseSchema,
    setDatabaseRoutines,
    selectedMetadataConnection,
    canDiscoverSelectedMetadata,
    handleDiscoverMetadata,
  } = model;

  return (
    <section className="metadata-section" id="metadata" aria-label="Database metadata">
    <div className="section-heading">
      <div>
        <p className="eyebrow">Metadata</p>
        <h3>Inspect connected database structure</h3>
      </div>
      {databaseSchema ? <span>{databaseSchema.tables.length} tables</span> : null}
    </div>

    {!canManageSelectedWorkspace ? (
      <AccessNotice message="Workspace admin access is required to inspect database metadata." />
    ) : (
      <>
        <div className="metadata-toolbar">
          <label>
            Database connection
            <select
              disabled={databaseConnections.length === 0}
              onChange={(event) => {
                setMetadataConnectionId(event.target.value);
                setDatabaseSchema(null);
                setDatabaseRoutines(null);
                setMetadataError(null);
                setMetadataView("tables");
              }}
              value={metadataConnectionId}
            >
              {databaseConnections.length === 0 ? (
                <option value="">No database connections</option>
              ) : null}
              {databaseConnections.map((connection) => (
                <option key={connection.id} value={connection.id}>
                  {connection.name}
                </option>
              ))}
            </select>
          </label>
      <button
        className="primary-button compact metadata-discover-button"
        disabled={
          !metadataConnectionId || !canDiscoverSelectedMetadata || isDiscoveringMetadata
        }
        onClick={() => void handleDiscoverMetadata()}
        type="button"
          >
            <Database size={17} />
            {isDiscoveringMetadata ? "Discovering" : "Discover metadata"}
          </button>
          <div
            className="metadata-view-toggle"
            role="group"
            aria-label="Metadata view"
          >
            <button
              type="button"
              className={metadataView === "tables" ? "active" : ""}
              aria-pressed={metadataView === "tables"}
              onClick={() => setMetadataView("tables")}
            >
              <Table size={15} />
              Tables
            </button>
            <button
              type="button"
              className={metadataView === "diagram" ? "active" : ""}
              aria-pressed={metadataView === "diagram"}
              onClick={() => setMetadataView("diagram")}
            >
              <Network size={15} />
              Diagram
            </button>
          </div>
        </div>

        {selectedMetadataConnection && !canDiscoverSelectedMetadata ? (
          <FormError>Metadata discovery is not supported for this database provider.</FormError>
        ) : null}
        {metadataError ? <FormError>{metadataError}</FormError> : null}

        {metadataView === "diagram" ? (
          databaseSchema && databaseSchema.tables.length > 0 ? (
            <div className="er-canvas">
              <Suspense
                fallback={<p className="empty-state">Loading diagram…</p>}
              >
                <LazyErDiagram
                  key={databaseSchema.schema_hash ?? "er"}
                  schema={databaseSchema}
                />
              </Suspense>
            </div>
          ) : (
            <article className="metadata-card">
              <p className="empty-state">
                Discover metadata to view the entity-relationship diagram.
              </p>
            </article>
          )
        ) : (
          <div className="metadata-grid">
            <SchemaPanel schema={databaseSchema} />
            <RoutinesPanel routines={databaseRoutines} />
          </div>
        )}
      </>
    )}
    </section>
  );
}
