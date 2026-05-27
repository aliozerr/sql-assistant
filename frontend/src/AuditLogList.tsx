import type { AuditLog } from "./types";

function formatAuditMetadataValue(value: unknown): string {
  if (value === null) {
    return "null";
  }
  if (typeof value === "boolean") {
    return value ? "yes" : "no";
  }
  if (typeof value === "string" || typeof value === "number") {
    return String(value);
  }
  return JSON.stringify(value);
}

export function AuditLogList({ logs }: { logs: AuditLog[] }) {
  if (logs.length === 0) {
    return (
      <article className="audit-card">
        <p className="empty-state">No workspace events yet.</p>
      </article>
    );
  }

  return (
    <div className="audit-list">
      {logs.map((log) => (
        <article key={log.id}>
          <div>
            <strong>{log.event_type}</strong>
            <span>{new Date(log.created_at).toLocaleString()}</span>
          </div>
          <div className="audit-metadata">
            {Object.entries(log.metadata).length === 0 ? (
              <span className="audit-metadata-empty">No metadata</span>
            ) : (
              Object.entries(log.metadata).map(([key, value]) => (
                <div key={key}>
                  <span>{key}</span>
                  <strong>{formatAuditMetadataValue(value)}</strong>
                </div>
              ))
            )}
          </div>
        </article>
      ))}
    </div>
  );
}
