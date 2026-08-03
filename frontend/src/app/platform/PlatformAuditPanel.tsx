import { useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";

import { getAuditLogStatus } from "../../AuditLogList";
import { FormError } from "../../FormError";
import {
  describePlatformRange,
  platformHasNextPage,
  platformHasPrevPage,
  platformNextOffset,
  platformPrevOffset,
} from "../../lib/platformAdmin";
import { PLATFORM_AUDIT_PAGE_LIMIT, type PlatformAdminModel } from "../usePlatformAdmin";

function formatMetadataValue(value: unknown): string {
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

type AuditDraft = {
  eventTypePrefix: string;
  userId: string;
  workspaceId: string;
  start: string;
  end: string;
};

export function PlatformAuditPanel({ model }: { model: PlatformAdminModel }) {
  const {
    auditFilters,
    auditList,
    isLoadingAudit,
    auditError,
    applyAuditFilters,
    setAuditOffset,
  } = model;

  const [draft, setDraft] = useState<AuditDraft>({
    eventTypePrefix: auditFilters.eventTypePrefix,
    userId: auditFilters.userId,
    workspaceId: auditFilters.workspaceId,
    start: auditFilters.start,
    end: auditFilters.end,
  });

  const events = auditList?.events ?? [];
  const total = auditList?.total ?? 0;
  const offset = auditFilters.offset;

  function updateDraft(partial: Partial<AuditDraft>): void {
    setDraft((current) => ({ ...current, ...partial }));
  }

  return (
    <section className="platform-audit" aria-label="Platform audit explorer">
      <form
        className="platform-audit-filters"
        onSubmit={(event) => {
          event.preventDefault();
          applyAuditFilters({
            eventTypePrefix: draft.eventTypePrefix.trim(),
            userId: draft.userId.trim(),
            workspaceId: draft.workspaceId.trim(),
            start: draft.start,
            end: draft.end,
          });
        }}
      >
        <label>
          Event type prefix
          <input
            onChange={(event) => updateDraft({ eventTypePrefix: event.target.value })}
            placeholder="platform_admin."
            value={draft.eventTypePrefix}
          />
        </label>
        <label>
          User ID
          <input
            onChange={(event) => updateDraft({ userId: event.target.value })}
            placeholder="user uuid"
            value={draft.userId}
          />
        </label>
        <label>
          Workspace ID
          <input
            onChange={(event) => updateDraft({ workspaceId: event.target.value })}
            placeholder="workspace uuid"
            value={draft.workspaceId}
          />
        </label>
        <label>
          From
          <input
            onChange={(event) => updateDraft({ start: event.target.value })}
            type="datetime-local"
            value={draft.start}
          />
        </label>
        <label>
          To
          <input
            onChange={(event) => updateDraft({ end: event.target.value })}
            type="datetime-local"
            value={draft.end}
          />
        </label>
        <div className="platform-audit-filter-actions">
          <button className="primary-button compact" type="submit">
            Apply
          </button>
          <button
            className="ghost-button compact"
            onClick={() => {
              const cleared: AuditDraft = {
                eventTypePrefix: "",
                userId: "",
                workspaceId: "",
                start: "",
                end: "",
              };
              setDraft(cleared);
              applyAuditFilters(cleared);
            }}
            type="button"
          >
            Clear
          </button>
        </div>
      </form>

      {auditError ? <FormError>{auditError}</FormError> : null}

      {events.length === 0 ? (
        <article className="audit-card">
          <p className="empty-state">
            {isLoadingAudit ? "Loading audit events…" : "No audit events match these filters."}
          </p>
        </article>
      ) : (
        <div className="audit-list platform-audit-list">
          {events.map((event) => {
            const status = getAuditLogStatus(event.event_type);
            const summaryEntries = Object.entries(event.metadata_summary);
            return (
              <article key={event.id}>
                <div className="audit-event-summary">
                  <div>
                    <span className={`audit-status-dot ${status.tone}`} />
                    <small>{status.label}</small>
                  </div>
                  <strong>{event.event_type}</strong>
                  <time dateTime={event.created_at}>
                    {new Date(event.created_at).toLocaleString()}
                  </time>
                </div>
                <div className="audit-metadata">
                  {summaryEntries.length === 0 ? (
                    <span className="audit-metadata-empty">No metadata</span>
                  ) : (
                    summaryEntries.map(([key, value]) => (
                      <div key={key}>
                        <span>{key}</span>
                        <strong>{formatMetadataValue(value)}</strong>
                      </div>
                    ))
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}

      <div className="platform-pagination">
        <span>{describePlatformRange(total, PLATFORM_AUDIT_PAGE_LIMIT, offset)}</span>
        <div className="platform-pagination-buttons">
          <button
            className="ghost-button compact"
            disabled={!platformHasPrevPage(offset) || isLoadingAudit}
            onClick={() => setAuditOffset(platformPrevOffset(PLATFORM_AUDIT_PAGE_LIMIT, offset))}
            type="button"
          >
            <ChevronLeft size={15} />
            Previous
          </button>
          <button
            className="ghost-button compact"
            disabled={
              !platformHasNextPage(total, PLATFORM_AUDIT_PAGE_LIMIT, offset) || isLoadingAudit
            }
            onClick={() =>
              setAuditOffset(platformNextOffset(total, PLATFORM_AUDIT_PAGE_LIMIT, offset))
            }
            type="button"
          >
            Next
            <ChevronRight size={15} />
          </button>
        </div>
      </div>
    </section>
  );
}
