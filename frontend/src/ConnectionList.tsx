import { Lock, Pencil, Shield, Trash2 } from "lucide-react";

import type { ConnectionTestResponse } from "./types";

type ConnectionListItem = {
  id: string;
  label: string;
  meta: string;
  result?: ConnectionTestResponse;
  isDeleting: boolean;
  isTesting: boolean;
  isRestricted?: boolean;
};

type ConnectionListProps = {
  emptyText: string;
  items: ConnectionListItem[];
  onDelete: (connectionId: string, connectionName: string) => void;
  onEdit: (connectionId: string) => void;
  onTest: (connectionId: string) => void;
  onManageAccess?: (connectionId: string) => void;
  onManagePolicy?: (connectionId: string) => void;
};

export function ConnectionList({
  emptyText,
  items,
  onDelete,
  onEdit,
  onTest,
  onManageAccess,
  onManagePolicy,
}: ConnectionListProps) {
  if (items.length === 0) {
    return <p className="empty-state">{emptyText}</p>;
  }

  return (
    <div className="connection-list-compact">
      {items.map((item) => (
        <article key={item.id}>
          <div className="connection-list-row">
            <div>
              <strong>
                {item.label}
                {item.isRestricted ? (
                  <span className="connection-restricted-badge" title="Access restricted">
                    <Lock size={12} aria-hidden />
                  </span>
                ) : null}
              </strong>
              <span>{item.meta}</span>
            </div>
            <div className="connection-row-actions">
              <button
                className="connection-test-button"
                disabled={item.isTesting || item.isDeleting}
                onClick={() => onTest(item.id)}
                type="button"
              >
                {item.isTesting ? "Testing" : "Test"}
              </button>
              <div className="connection-row-secondary-actions">
                {onManageAccess ? (
                  <button
                    aria-label={`Manage access for ${item.label}`}
                    className="connection-icon-button"
                    disabled={item.isDeleting}
                    onClick={() => onManageAccess(item.id)}
                    type="button"
                  >
                    <Lock size={15} />
                  </button>
                ) : null}
                {onManagePolicy ? (
                  <button
                    aria-label={`Manage data access policy for ${item.label}`}
                    className="connection-icon-button"
                    disabled={item.isDeleting}
                    onClick={() => onManagePolicy(item.id)}
                    type="button"
                  >
                    <Shield size={15} />
                  </button>
                ) : null}
                <button
                  aria-label={`Edit ${item.label}`}
                  className="connection-icon-button"
                  disabled={item.isDeleting}
                  onClick={() => onEdit(item.id)}
                  type="button"
                >
                  <Pencil size={15} />
                </button>
                <button
                  aria-label={`Delete ${item.label}`}
                  className="connection-icon-button danger"
                  disabled={item.isDeleting}
                  onClick={() => onDelete(item.id, item.label)}
                  type="button"
                >
                  <Trash2 size={15} />
                </button>
              </div>
            </div>
          </div>
          {item.result ? (
            <p
              className={
                item.result.is_successful
                  ? "connection-test-result success"
                  : "connection-test-result failure"
              }
            >
              {item.result.message}
            </p>
          ) : null}
        </article>
      ))}
    </div>
  );
}
