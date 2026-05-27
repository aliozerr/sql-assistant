import { Trash2 } from "lucide-react";

import type { ConnectionTestResponse } from "./types";

type ConnectionListItem = {
  id: string;
  label: string;
  meta: string;
  result?: ConnectionTestResponse;
  isDeleting: boolean;
  isTesting: boolean;
};

type ConnectionListProps = {
  emptyText: string;
  items: ConnectionListItem[];
  onDelete: (connectionId: string, connectionName: string) => void;
  onTest: (connectionId: string) => void;
};

export function ConnectionList({
  emptyText,
  items,
  onDelete,
  onTest,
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
              <strong>{item.label}</strong>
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
              <button
                aria-label={`Delete ${item.label}`}
                className="connection-delete-button"
                disabled={item.isDeleting}
                onClick={() => onDelete(item.id, item.label)}
                type="button"
              >
                <Trash2 size={15} />
              </button>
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
