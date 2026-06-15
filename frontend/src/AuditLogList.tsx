import { useState } from "react";

import type { AuditLog } from "./types";

type AuditLogCategory = "all" | "chat" | "schema" | "memory" | "auth";

const auditLogCategories: Array<{ id: AuditLogCategory; label: string }> = [
  { id: "all", label: "All" },
  { id: "chat", label: "Chat" },
  { id: "schema", label: "Schema" },
  { id: "memory", label: "Memory" },
  { id: "auth", label: "Auth" },
];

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

function getAuditLogCategory(eventType: string): AuditLogCategory {
  if (eventType.startsWith("chat_") || eventType.startsWith("chat.")) {
    return "chat";
  }
  if (
    eventType.includes("schema") ||
    eventType.includes("routine") ||
    eventType.includes("database_connection")
  ) {
    return "schema";
  }
  if (eventType.includes("memory")) {
    return "memory";
  }
  if (eventType.includes("auth") || eventType.includes("user") || eventType.includes("session")) {
    return "auth";
  }
  return "all";
}

type AuditLogStatus = { label: string; tone: "success" | "failure" };

// Failure events (e.g. auth.login_failed / auth.login_locked) must not render
// as a green "Succeeded" in a security audit view.
export function getAuditLogStatus(eventType: string): AuditLogStatus {
  if (/fail|lock|denied|error|reject|invalid|unauthorized/.test(eventType.toLowerCase())) {
    return { label: "Failed", tone: "failure" };
  }
  return { label: "Succeeded", tone: "success" };
}

export function AuditLogList({ isLoading, logs }: { isLoading: boolean; logs: AuditLog[] }) {
  const [selectedCategory, setSelectedCategory] = useState<AuditLogCategory>("all");
  const filteredLogs =
    selectedCategory === "all"
      ? logs
      : logs.filter((log) => getAuditLogCategory(log.event_type) === selectedCategory);

  if (isLoading && logs.length === 0) {
    return (
      <div className="audit-loading-list" aria-label="Loading audit logs">
        {Array.from({ length: 4 }).map((_, index) => (
          <article aria-hidden="true" key={index}>
            <div />
            <div />
          </article>
        ))}
      </div>
    );
  }

  if (logs.length === 0) {
    return (
      <article className="audit-card">
        <p className="empty-state">No workspace events yet.</p>
      </article>
    );
  }

  return (
    <>
      <div className="audit-filter-tabs" aria-label="Audit log filters">
        {auditLogCategories.map((category) => (
          <button
            className={selectedCategory === category.id ? "active" : ""}
            key={category.id}
            onClick={() => setSelectedCategory(category.id)}
            type="button"
          >
            {category.label}
          </button>
        ))}
      </div>

      {filteredLogs.length === 0 ? (
        <article className="audit-card">
          <p className="empty-state">No events match this filter.</p>
        </article>
      ) : (
        <div className="audit-list">
          {filteredLogs.map((log) => (
            <article key={log.id}>
              <div className="audit-event-summary">
                <div>
                  {(() => {
                    const status = getAuditLogStatus(log.event_type);
                    return (
                      <>
                        <span className={`audit-status-dot ${status.tone}`} />
                        <small>{status.label}</small>
                      </>
                    );
                  })()}
                </div>
                <strong>{log.event_type}</strong>
                <time dateTime={log.created_at}>{new Date(log.created_at).toLocaleString()}</time>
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
      )}
    </>
  );
}
