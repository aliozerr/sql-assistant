import { useState } from "react";

import { Check, Copy, X } from "lucide-react";

import { FormError } from "./FormError";
import { formatSqlForDisplay } from "./lib/sqlFormat";
import type {
  DatabaseConnection,
  QueryMemoryCandidate,
  QueryMemoryReviewFilter,
  QueryMemoryCandidateStatus,
} from "./types";

type MemoryReviewPanelProps = {
  candidates: QueryMemoryCandidate[];
  databaseConnections: DatabaseConnection[];
  error: string | null;
  isLoading: boolean;
  reviewingCandidateIds: string[];
  selectedDatabaseConnectionId: string;
  selectedReviewFilter: QueryMemoryReviewFilter;
  selectedStatus: QueryMemoryCandidateStatus | "all";
  onDatabaseConnectionChange: (connectionId: string) => void;
  onReviewFilterChange: (reviewFilter: QueryMemoryReviewFilter) => void;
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
  selectedReviewFilter,
  selectedStatus,
  onDatabaseConnectionChange,
  onReviewFilterChange,
  onReviewCandidate,
  onStatusChange,
}: MemoryReviewPanelProps) {
  const [copiedCandidateId, setCopiedCandidateId] = useState<string | null>(null);
  const selectedDatabaseName =
    databaseConnections.find((connection) => connection.id === selectedDatabaseConnectionId)
      ?.name ?? "All databases";

  function copyCandidateSql(candidate: QueryMemoryCandidate): void {
    if (!navigator.clipboard) {
      return;
    }
    void navigator.clipboard.writeText(formatSqlForDisplay(candidate.sql)).then(() => {
      setCopiedCandidateId(candidate.id);
      window.setTimeout(() => setCopiedCandidateId(null), 1600);
    });
  }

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
        <label>
          Queue
          <select
            onChange={(event) =>
              onReviewFilterChange(event.target.value as QueryMemoryReviewFilter)
            }
            value={selectedReviewFilter}
          >
            <option value="all">All signals</option>
            <option value="approval_candidate">Ready to approve</option>
            <option value="needs_review">Needs review</option>
            <option value="rejection_candidate">Likely reject</option>
            <option value="approved_needs_review">Approved at risk</option>
          </select>
        </label>
      </div>

      {error ? <FormError>{error}</FormError> : null}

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
                <div className="memory-details-heading">
                  <strong>SQL</strong>
                  <button
                    className="ghost-button compact"
                    onClick={() => copyCandidateSql(candidate)}
                    type="button"
                  >
                    <Copy size={14} />
                    {copiedCandidateId === candidate.id ? "Copied" : "Copy"}
                  </button>
                </div>
                <pre>{formatSqlForDisplay(candidate.sql)}</pre>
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
                <span>Health</span>
                <strong>{formatMemoryHealth(candidate.review_metadata).label}</strong>
                <small>{formatMemoryHealth(candidate.review_metadata).hint}</small>
              </div>
              <div className="memory-recommendation-cell">
                <span>Recommendation</span>
                <strong>{formatReviewRecommendation(candidate.review_metadata).label}</strong>
                <small>{formatReviewRecommendation(candidate.review_metadata).hint}</small>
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
  const neutral = typeof summary.neutral === "number" ? summary.neutral : 0;
  const negative = typeof summary.negative === "number" ? summary.negative : 0;
  const latestRating =
    typeof summary.latest_rating === "string" ? summary.latest_rating : "mixed";
  const latestReason = typeof summary.latest_reason === "string" ? summary.latest_reason : "";
  const reasonText = latestReason ? ` · ${truncateFeedbackReason(latestReason)}` : "";
  return `${latestRating} (${positive}+ / ${neutral} neutral / ${negative}-)${reasonText}`;
}

type ReviewRecommendationDisplay = {
  hint: string;
  label: string;
};

function formatMemoryHealth(metadata: Record<string, unknown>): ReviewRecommendationDisplay {
  const health =
    typeof metadata.health === "object" &&
    metadata.health !== null &&
    !Array.isArray(metadata.health)
      ? (metadata.health as Record<string, unknown>)
      : null;
  if (health === null) {
    return {
      label: "unknown",
      hint: "Health has not been computed for this memory.",
    };
  }

  const status = typeof health.status === "string" ? health.status : "unknown";
  const reasons = Array.isArray(health.reasons)
    ? health.reasons.filter((reason): reason is string => typeof reason === "string")
    : [];
  return {
    label: status.replaceAll("_", " "),
    hint: reasons.length > 0 ? formatRecommendationReasons(reasons) : memoryHealthHint(status),
  };
}

function memoryHealthHint(status: string): string {
  if (status === "healthy") {
    return "No review pressure detected.";
  }
  if (status === "stale_schema") {
    return "Schema hash changed since approval.";
  }
  if (status === "negative_feedback") {
    return "Negative feedback exists for the answer.";
  }
  if (status === "judge_warning") {
    return "Judge metadata asks for attention.";
  }
  if (status === "quality_warning") {
    return "Deterministic quality checks ask for attention.";
  }
  return "Not enough health evidence is available.";
}

function formatReviewRecommendation(metadata: Record<string, unknown>): ReviewRecommendationDisplay {
  const recommendation =
    typeof metadata.recommendation === "object" &&
    metadata.recommendation !== null &&
    !Array.isArray(metadata.recommendation)
      ? (metadata.recommendation as Record<string, unknown>)
      : null;
  if (recommendation === null) {
    return {
      label: "none",
      hint: "No recommendation was recorded for this memory.",
    };
  }

  const recommendationStatus =
    typeof recommendation.recommendation === "string"
      ? recommendation.recommendation
      : "needs_review";
  const label =
    typeof recommendation.recommendation === "string"
      ? recommendationStatus.replaceAll("_", " ")
      : "needs review";
  const score = typeof recommendation.score === "number" ? recommendation.score : null;
  const reasons = Array.isArray(recommendation.reasons)
    ? recommendation.reasons.filter((reason): reason is string => typeof reason === "string")
    : [];
  const reasonText = reasons.length > 0 ? ` Signals: ${formatRecommendationReasons(reasons)}.` : "";
  return {
    label: score === null ? label : `${label} (${Math.round(score * 100)}%)`,
    hint: `${recommendationHint(recommendationStatus)}${reasonText}`,
  };
}

function recommendationHint(status: string): string {
  if (status === "approve_candidate") {
    return "Review the SQL/result once, then approve if it is reusable.";
  }
  if (status === "reject_candidate") {
    return "Reject unless manual inspection finds a safe reusable pattern.";
  }
  return "Check SQL correctness, answer grounding, result shape, and feedback before approval.";
}

function formatRecommendationReasons(reasons: string[]): string {
  return reasons
    .map((reason) => reason.replaceAll("_", " "))
    .slice(0, 4)
    .join(", ");
}

function truncateFeedbackReason(reason: string): string {
  return reason.length > 32 ? `${reason.slice(0, 29)}...` : reason;
}
