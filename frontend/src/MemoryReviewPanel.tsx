import { Check, X } from "lucide-react";

import type {
  DatabaseConnection,
  QueryMemoryCandidate,
  QueryMemoryCandidateStatus,
} from "./types";

type MemoryReviewPanelProps = {
  candidates: QueryMemoryCandidate[];
  databaseConnections: DatabaseConnection[];
  error: string | null;
  isLoading: boolean;
  reviewingCandidateIds: string[];
  selectedDatabaseConnectionId: string;
  selectedStatus: QueryMemoryCandidateStatus | "all";
  onDatabaseConnectionChange: (connectionId: string) => void;
  onReviewCandidate: (candidate: QueryMemoryCandidate, status: QueryMemoryCandidateStatus) => void;
  onStatusChange: (status: QueryMemoryCandidateStatus | "all") => void;
};

export function MemoryReviewPanel({
  candidates,
  databaseConnections,
  error,
  isLoading,
  reviewingCandidateIds,
  selectedDatabaseConnectionId,
  selectedStatus,
  onDatabaseConnectionChange,
  onReviewCandidate,
  onStatusChange,
}: MemoryReviewPanelProps) {
  const selectedDatabaseName =
    databaseConnections.find((connection) => connection.id === selectedDatabaseConnectionId)
      ?.name ?? "All databases";

  return (
    <section className="memory-section" id="memory" aria-label="Query memory review">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Memory</p>
          <h3>Review reusable query memories</h3>
        </div>
        {isLoading ? <span>Loading</span> : <span>{candidates.length} memories</span>}
      </div>

      <div className="memory-toolbar">
        <label>
          Database
          <select
            onChange={(event) => onDatabaseConnectionChange(event.target.value)}
            value={selectedDatabaseConnectionId}
          >
            <option value="">All databases</option>
            {databaseConnections.map((connection) => (
              <option key={connection.id} value={connection.id}>
                {connection.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Status
          <select
            onChange={(event) =>
              onStatusChange(event.target.value as QueryMemoryCandidateStatus | "all")
            }
            value={selectedStatus}
          >
            <option value="candidate">Candidate</option>
            <option value="approved">Approved</option>
            <option value="rejected">Rejected</option>
            <option value="all">All</option>
          </select>
        </label>
      </div>

      {error ? <p className="form-error">{error}</p> : null}

      <div className="memory-list">
        {!isLoading && candidates.length === 0 ? (
          <p className="empty-state">No query memories for {selectedDatabaseName}.</p>
        ) : null}
        {candidates.map((candidate) => (
          <article className="memory-item" key={candidate.id}>
            <div className="memory-item-header">
              <div>
                <span className={`memory-status ${candidate.status}`}>{candidate.status}</span>
                {candidate.confidence !== null ? (
                  <span className="memory-confidence">
                    {Math.round(candidate.confidence * 100)}% confidence
                  </span>
                ) : null}
              </div>
              <small>{new Date(candidate.created_at).toLocaleString()}</small>
            </div>

            <div className="memory-question">
              <strong>Question</strong>
              <p>{candidate.question}</p>
            </div>

            <details className="memory-details">
              <summary>SQL and answer</summary>
              <div>
                <strong>SQL</strong>
                <pre>{candidate.sql}</pre>
              </div>
              <div>
                <strong>Answer</strong>
                <p>{candidate.answer}</p>
              </div>
            </details>

            <div className="memory-meta-grid">
              <div>
                <span>SQL hash</span>
                <strong>{candidate.sql_hash.slice(0, 12)}</strong>
              </div>
              <div>
                <span>Schema hash</span>
                <strong>{candidate.schema_hash?.slice(0, 12) ?? "none"}</strong>
              </div>
              <div>
                <span>Rows</span>
                <strong>{formatMetadataNumber(candidate.execution_metadata.row_count)}</strong>
              </div>
              <div>
                <span>Duration</span>
                <strong>{formatDuration(candidate.execution_metadata.duration_ms)}</strong>
              </div>
              <div>
                <span>Embedding</span>
                <strong>{formatEmbeddingStatus(candidate)}</strong>
              </div>
              <div>
                <span>Feedback</span>
                <strong>{formatFeedbackSummary(candidate.feedback_summary)}</strong>
              </div>
              <div>
                <span>Recommendation</span>
                <strong>{formatReviewRecommendation(candidate.review_metadata)}</strong>
              </div>
            </div>

            <div className="memory-actions">
              <button
                className="ghost-button compact"
                disabled={
                  candidate.status === "approved" || reviewingCandidateIds.includes(candidate.id)
                }
                onClick={() => onReviewCandidate(candidate, "approved")}
                type="button"
              >
                <Check size={16} />
                Approve
              </button>
              <button
                className="ghost-button compact danger"
                disabled={
                  candidate.status === "rejected" || reviewingCandidateIds.includes(candidate.id)
                }
                onClick={() => onReviewCandidate(candidate, "rejected")}
                type="button"
              >
                <X size={16} />
                Reject
              </button>
            </div>
          </article>
        ))}
      </div>
    </section>
  );
}

function formatMetadataNumber(value: unknown): string {
  return typeof value === "number" && Number.isFinite(value) ? value.toString() : "0";
}

function formatDuration(value: unknown): string {
  return typeof value === "number" && Number.isFinite(value) ? `${value} ms` : "unknown";
}

function formatEmbeddingStatus(candidate: QueryMemoryCandidate): string {
  if (candidate.embedding_status === null) {
    return "not created";
  }
  return candidate.embedding_error_code ? `${candidate.embedding_status} (needs refresh)` : candidate.embedding_status;
}

function formatFeedbackSummary(summary: Record<string, unknown>): string {
  const total = typeof summary.total === "number" ? summary.total : 0;
  if (total === 0) {
    return "none";
  }

  const positive = typeof summary.positive === "number" ? summary.positive : 0;
  const negative = typeof summary.negative === "number" ? summary.negative : 0;
  const latestRating =
    typeof summary.latest_rating === "string" ? summary.latest_rating : "mixed";
  return `${latestRating} (${positive}+ / ${negative}-)`;
}

function formatReviewRecommendation(metadata: Record<string, unknown>): string {
  const recommendation =
    typeof metadata.recommendation === "object" &&
    metadata.recommendation !== null &&
    !Array.isArray(metadata.recommendation)
      ? (metadata.recommendation as Record<string, unknown>)
      : null;
  if (recommendation === null) {
    return "none";
  }

  const label =
    typeof recommendation.recommendation === "string"
      ? recommendation.recommendation.replaceAll("_", " ")
      : "needs review";
  const score = typeof recommendation.score === "number" ? recommendation.score : null;
  return score === null ? label : `${label} (${Math.round(score * 100)}%)`;
}
