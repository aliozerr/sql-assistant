from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Self
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from sql_assistant.platform.models import (
    ChatMessageFeedbackRating,
    ChatMessageRole,
    DataAccessPolicyRuleType,
    DatabaseProviderType,
    LLMProviderType,
    QueryMemoryCandidateStatus,
    ResponseLanguage,
    ScheduleFrequency,
    ScheduleRunStatus,
    WorkspaceRole,
)


class WorkspaceCreateRequest(BaseModel):
    """Payload for creating a workspace."""

    name: str = Field(min_length=1, max_length=255)
    slug: str | None = Field(default=None, min_length=1, max_length=120)


class WorkspaceResponse(BaseModel):
    """Workspace fields returned by workspace endpoints."""

    id: UUID
    name: str
    slug: str
    role: WorkspaceRole
    response_language: ResponseLanguage
    improvement_telemetry_enabled: bool
    llm_schema_sample_sharing_enabled: bool
    llm_result_sharing_enabled: bool
    query_memory_embedding_sharing_enabled: bool


class WorkspaceUpdateRequest(BaseModel):
    """Payload for updating workspace settings.

    Every setting is optional so callers can update them independently; at
    least one must be present (validated below).
    """

    response_language: ResponseLanguage | None = None
    improvement_telemetry_enabled: bool | None = None
    llm_schema_sample_sharing_enabled: bool | None = None
    llm_result_sharing_enabled: bool | None = None
    query_memory_embedding_sharing_enabled: bool | None = None

    @model_validator(mode="after")
    def _require_at_least_one_setting(self) -> Self:
        if all(
            value is None
            for value in (
                self.response_language,
                self.improvement_telemetry_enabled,
                self.llm_schema_sample_sharing_enabled,
                self.llm_result_sharing_enabled,
                self.query_memory_embedding_sharing_enabled,
            )
        ):
            raise ValueError(
                "Provide at least one workspace setting to update."
            )
        return self


class WorkspaceMemberResponse(BaseModel):
    """Workspace member fields returned to workspace administrators."""

    id: UUID
    workspace_id: UUID
    user_id: UUID
    email: str
    full_name: str | None
    role: WorkspaceRole
    created_at: datetime
    updated_at: datetime


class WorkspaceMemberRoleUpdateRequest(BaseModel):
    """Payload for updating a workspace member role."""

    role: WorkspaceRole

    @field_validator("role")
    @classmethod
    def reject_owner_role(cls, value: WorkspaceRole) -> WorkspaceRole:
        """Keep ownership transfer out of ordinary role updates."""

        if value == WorkspaceRole.OWNER:
            raise ValueError("Workspace ownership cannot be assigned by this endpoint.")
        return value


class WorkspaceInvitationCreateRequest(BaseModel):
    """Payload for inviting a user to a workspace."""

    email: str = Field(min_length=3, max_length=320)
    role: WorkspaceRole = WorkspaceRole.MEMBER

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        """Normalize invitation email addresses."""

        normalized_value = value.strip().lower()
        if "@" not in normalized_value:
            raise ValueError("Invitation email must be valid.")
        return normalized_value

    @field_validator("role")
    @classmethod
    def reject_owner_role(cls, value: WorkspaceRole) -> WorkspaceRole:
        """Prevent invitations from assigning workspace ownership."""

        if value == WorkspaceRole.OWNER:
            raise ValueError("Workspace owner role cannot be assigned by invitation.")
        return value


class WorkspaceInvitationResponse(BaseModel):
    """Workspace invitation fields returned to workspace admins."""

    id: UUID
    workspace_id: UUID
    email: str
    role: WorkspaceRole
    status: str
    expires_at: datetime
    accepted_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime
    updated_at: datetime
    invitation_token: str | None = None


class WorkspaceInvitationPublicResponse(BaseModel):
    """Public, secretless invitation details for onboarding screens."""

    workspace_id: UUID
    workspace_name: str
    email: str
    role: WorkspaceRole
    status: str
    expires_at: datetime


class WorkspaceInvitationAcceptResponse(BaseModel):
    """Response returned after accepting a workspace invitation."""

    workspace: WorkspaceResponse
    invitation: WorkspaceInvitationResponse


class ChatSessionCreateRequest(BaseModel):
    """Payload for creating a workspace-scoped chat session."""

    title: str | None = Field(default=None, max_length=255)


class ChatSessionResponse(BaseModel):
    """Chat session fields returned by session endpoints."""

    id: UUID
    workspace_id: UUID
    title: str
    created_at: datetime
    updated_at: datetime


class ChatMessageCreateRequest(BaseModel):
    """Payload for creating a user message inside a chat session."""

    content: str = Field(min_length=1, max_length=12000)

    @field_validator("content")
    @classmethod
    def normalize_content(cls, value: str) -> str:
        """Normalize message content and reject blank messages."""

        normalized_value = value.strip()
        if not normalized_value:
            raise ValueError("Message content cannot be blank.")
        return normalized_value


class ChatMessageResponse(BaseModel):
    """Chat message fields returned by message endpoints."""

    id: UUID
    workspace_id: UUID
    chat_session_id: UUID
    role: ChatMessageRole
    content: str
    metadata: dict[str, object]
    created_at: datetime
    updated_at: datetime


class ChatQuestionRequest(BaseModel):
    """Payload for asking a question inside a chat session."""

    question: str = Field(min_length=1, max_length=12000)
    llm_provider_connection_id: UUID
    database_connection_id: UUID

    @field_validator("question")
    @classmethod
    def normalize_question(cls, value: str) -> str:
        """Normalize question content and reject blank questions."""

        normalized_value = value.strip()
        if not normalized_value:
            raise ValueError("Question cannot be blank.")
        return normalized_value


class ChatQuestionResponse(BaseModel):
    """Placeholder query contract response before the SQL pipeline is wired."""

    user_message: ChatMessageResponse
    assistant_message: ChatMessageResponse


class ChatSqlRerunRequest(BaseModel):
    """Payload for re-running user-edited SQL from an assistant message."""

    sql: str = Field(min_length=1, max_length=20000)

    @field_validator("sql")
    @classmethod
    def normalize_sql(cls, value: str) -> str:
        """Normalize edited SQL text and reject blank input."""

        normalized_value = value.strip()
        if not normalized_value:
            raise ValueError("SQL cannot be blank.")
        return normalized_value


class ChatSqlRerunResponse(BaseModel):
    """Assistant message produced by re-running user-edited SQL."""

    assistant_message: ChatMessageResponse


class ChatMessageFeedbackUpsertRequest(BaseModel):
    """Payload for creating or updating feedback for an assistant message."""

    rating: ChatMessageFeedbackRating
    reason: str | None = Field(default=None, max_length=120)
    metadata: dict[str, object] = Field(default_factory=dict)

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str | None) -> str | None:
        """Normalize optional feedback reason text."""

        if value is None:
            return None
        normalized_value = value.strip()
        return normalized_value or None


class ChatMessageFeedbackResponse(BaseModel):
    """Feedback fields returned by chat message feedback endpoints."""

    id: UUID
    workspace_id: UUID
    chat_session_id: UUID
    chat_message_id: UUID
    rating: ChatMessageFeedbackRating
    reason: str | None
    metadata: dict[str, object]
    created_at: datetime
    updated_at: datetime


class AuditLogResponse(BaseModel):
    """Audit log fields returned by workspace audit endpoints."""

    id: UUID
    user_id: UUID | None
    workspace_id: UUID | None
    event_type: str
    metadata: dict[str, object]
    created_at: datetime


class MetricsTotalsResponse(BaseModel):
    """Workspace-level aggregate metric totals."""

    event_count: int
    succeeded_count: int
    failed_count: int
    skipped_count: int
    success_rate: float | None
    average_duration_ms: float | None
    p50_duration_ms: float | None
    p95_duration_ms: float | None
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None


class MetricsCountResponse(BaseModel):
    """Named metric count for chart-friendly breakdowns."""

    name: str
    count: int


class MetricsOperationSummaryResponse(BaseModel):
    """Aggregate metrics for one measured operation type."""

    operation_type: str
    event_count: int
    succeeded_count: int
    failed_count: int
    skipped_count: int
    average_duration_ms: float | None
    p50_duration_ms: float | None
    p95_duration_ms: float | None
    total_tokens: int | None


class MetricsModelSummaryResponse(BaseModel):
    """Aggregate metrics for one provider/model pairing."""

    provider_type: str | None
    model: str | None
    event_count: int
    average_duration_ms: float | None
    p50_duration_ms: float | None
    p95_duration_ms: float | None
    total_tokens: int | None


class MetricsDailyUsageResponse(BaseModel):
    """Aggregate usage metrics for one calendar day."""

    date: date
    event_count: int
    average_duration_ms: float | None
    total_tokens: int | None


class WorkspaceMetricsSummaryResponse(BaseModel):
    """Secretless metrics summary returned by workspace metrics endpoints."""

    workspace_id: UUID
    totals: MetricsTotalsResponse
    status_counts: list[MetricsCountResponse]
    operation_counts: list[MetricsCountResponse]
    operation_summaries: list[MetricsOperationSummaryResponse]
    model_summaries: list[MetricsModelSummaryResponse]
    daily_usage: list[MetricsDailyUsageResponse]


class WorkspaceMetricsResetResponse(BaseModel):
    """Result of clearing a workspace's usage metrics."""

    workspace_id: UUID
    deleted_event_count: int


class QueryMemoryCandidateReviewRequest(BaseModel):
    """Payload for reviewing a query memory candidate."""

    status: QueryMemoryCandidateStatus
    review_note: str | None = Field(default=None, max_length=1000)


class QueryMemoryReviewFilter(StrEnum):
    """Review queue filters derived from query memory recommendation metadata."""

    ALL = "all"
    NEEDS_REVIEW = "needs_review"
    APPROVAL_CANDIDATE = "approval_candidate"
    REJECTION_CANDIDATE = "rejection_candidate"
    APPROVED_NEEDS_REVIEW = "approved_needs_review"


class QueryMemoryCandidateResponse(BaseModel):
    """Query memory candidate fields returned for review workflows."""

    id: UUID
    workspace_id: UUID
    database_connection_id: UUID
    user_id: UUID | None
    chat_session_id: UUID | None
    user_message_id: UUID | None
    assistant_message_id: UUID | None
    status: QueryMemoryCandidateStatus
    question: str
    sql: str
    sql_hash: str
    answer: str
    database_provider_type: DatabaseProviderType
    schema_hash: str | None
    confidence: float | None
    generation_metadata: dict[str, object]
    execution_metadata: dict[str, object]
    review_metadata: dict[str, object]
    feedback_summary: dict[str, object]
    embedding_status: str | None
    embedding_error_code: str | None
    created_at: datetime
    updated_at: datetime


class QueryMemoryEmbeddingBackfillResponse(BaseModel):
    """Summary returned after retrying query memory embeddings."""

    attempted: int
    embedded: int
    failed: int
    skipped: int


class MaintenanceRunStatusResponse(BaseModel):
    """Secretless maintenance run fields returned to workspace admins."""

    id: UUID
    task_name: str
    status: str
    started_at: datetime
    completed_at: datetime | None
    summary: dict[str, object]
    error_code: str | None


class WorkspaceOperationalStatusResponse(BaseModel):
    """Workspace operational status returned to administrators."""

    workspace_id: UUID
    maintenance_runs: list[MaintenanceRunStatusResponse]


class LLMProviderConnectionCreateRequest(BaseModel):
    """Payload for creating a workspace-scoped LLM provider connection."""

    name: str = Field(min_length=1, max_length=120)
    provider_type: LLMProviderType
    api_key: str | None = Field(default=None, max_length=4096)
    base_url: str | None = Field(default=None, max_length=500)
    default_model: str = Field(min_length=1, max_length=200)

    @field_validator("base_url")
    @classmethod
    def normalize_base_url(cls, value: str | None) -> str | None:
        """Normalize optional provider base URLs before provider-specific checks."""

        if value is None:
            return None
        normalized_value = value.strip()
        return normalized_value or None

    @model_validator(mode="after")
    def validate_provider_credentials(self) -> Self:
        """Restrict base URLs to compatible/local providers; require a key elsewhere."""

        validate_llm_provider_base_url(self.provider_type, self.base_url)
        if self.provider_type != LLMProviderType.LOCAL and not self.api_key:
            raise ValueError("API key is required for this provider.")
        return self


class LLMProviderConnectionUpdateRequest(BaseModel):
    """Payload for updating a workspace-scoped LLM provider connection."""

    name: str = Field(min_length=1, max_length=120)
    provider_type: LLMProviderType
    api_key: str | None = Field(default=None, min_length=1, max_length=4096)
    base_url: str | None = Field(default=None, max_length=500)
    default_model: str = Field(min_length=1, max_length=200)

    @field_validator("base_url")
    @classmethod
    def normalize_base_url(cls, value: str | None) -> str | None:
        """Normalize optional provider base URLs before provider-specific checks."""

        if value is None:
            return None
        normalized_value = value.strip()
        return normalized_value or None

    @model_validator(mode="after")
    def validate_provider_base_url(self) -> Self:
        """Restrict custom base URLs to OpenAI-compatible provider connections."""

        validate_llm_provider_base_url(self.provider_type, self.base_url)
        return self


def validate_llm_provider_base_url(
    provider_type: LLMProviderType,
    base_url: str | None,
) -> None:
    """Validate whether a provider type may use a custom base URL."""

    if provider_type in (LLMProviderType.OPENAI_COMPATIBLE, LLMProviderType.LOCAL):
        if not base_url:
            raise ValueError("Base URL is required for OpenAI-compatible and local providers.")
        return
    if base_url:
        raise ValueError("Base URL is only supported for OpenAI-compatible and local providers.")


class LLMProviderConnectionResponse(BaseModel):
    """LLM provider connection fields returned without secret data."""

    id: UUID
    workspace_id: UUID
    name: str
    provider_type: LLMProviderType
    base_url: str | None
    default_model: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class LLMProviderConnectionSelectorResponse(BaseModel):
    """Member-safe LLM provider fields used for chat selection."""

    id: UUID
    name: str
    provider_type: LLMProviderType
    is_active: bool


class LLMProviderConnectionTestResponse(BaseModel):
    """LLM provider connection health check result returned by test endpoints."""

    is_successful: bool
    message: str


class DatabaseConnectionCreateRequest(BaseModel):
    """Payload for creating a workspace-scoped database connection."""

    name: str = Field(min_length=1, max_length=120)
    provider_type: DatabaseProviderType
    database_name: str = Field(min_length=1, max_length=255)
    host: str | None = Field(default=None, max_length=255)
    port: int | None = Field(default=None, ge=1, le=65535)
    username: str | None = Field(default=None, max_length=255)
    password: str | None = Field(default=None, min_length=1, max_length=4096)
    ssl_mode: str | None = Field(default=None, max_length=80)
    connection_options: dict[str, object] = Field(default_factory=dict)


class DatabaseConnectionUpdateRequest(BaseModel):
    """Payload for updating a workspace-scoped database connection."""

    name: str = Field(min_length=1, max_length=120)
    provider_type: DatabaseProviderType
    database_name: str = Field(min_length=1, max_length=255)
    host: str | None = Field(default=None, max_length=255)
    port: int | None = Field(default=None, ge=1, le=65535)
    username: str | None = Field(default=None, max_length=255)
    password: str | None = Field(default=None, min_length=1, max_length=4096)
    ssl_mode: str | None = Field(default=None, max_length=80)
    connection_options: dict[str, object] = Field(default_factory=dict)


class DatabaseConnectionResponse(BaseModel):
    """Database connection fields returned without secret data."""

    id: UUID
    workspace_id: UUID
    name: str
    provider_type: DatabaseProviderType
    database_name: str
    host: str | None
    port: int | None
    username: str | None
    ssl_mode: str | None
    connection_options: dict[str, object]
    is_active: bool
    access_restricted: bool
    created_at: datetime
    updated_at: datetime


class DatabaseConnectionSelectorResponse(BaseModel):
    """Member-safe database connection fields used for chat selection."""

    id: UUID
    name: str
    provider_type: DatabaseProviderType
    is_active: bool


class DatabaseConnectionAccessUpdateRequest(BaseModel):
    """Payload for toggling a connection's access restriction marker."""

    access_restricted: bool


class DatabaseConnectionAccessGrantRequest(BaseModel):
    """Payload for granting a workspace member access to a connection."""

    user_id: UUID


class DatabaseConnectionAccessGrantResponse(BaseModel):
    """One member's access grant to a restricted connection."""

    user_id: UUID
    email: str
    full_name: str | None
    granted_at: datetime


class DatabaseConnectionAccessResponse(BaseModel):
    """A connection's access configuration returned to workspace admins."""

    database_connection_id: UUID
    access_restricted: bool
    grants: list[DatabaseConnectionAccessGrantResponse]


class DataAccessPolicyRuleCreateRequest(BaseModel):
    """Payload for adding one deny rule to a connection's data access policy."""

    rule_type: DataAccessPolicyRuleType
    table_name: str = Field(min_length=1, max_length=255)
    column_name: str | None = Field(default=None, max_length=255)


class DataAccessPolicyRuleResponse(BaseModel):
    """One table/column deny rule attached to a database connection.

    ``column_name`` is the empty string for ``deny_table`` rules, matching how
    the rule is stored.
    """

    id: UUID
    rule_type: DataAccessPolicyRuleType
    table_name: str
    column_name: str
    created_at: datetime


class DataAccessPolicyRulesResponse(BaseModel):
    """A connection's data access policy rules returned to workspace admins."""

    database_connection_id: UUID
    rules: list[DataAccessPolicyRuleResponse]


class DatabaseConnectionTestResponse(BaseModel):
    """Database connection health check result returned by test endpoints."""

    is_successful: bool
    message: str


class DatabaseColumnMetadataResponse(BaseModel):
    """Column metadata returned by schema discovery endpoints."""

    name: str
    data_type: str
    is_nullable: bool
    default: str | None


class DatabaseForeignKeyMetadataResponse(BaseModel):
    """Foreign key metadata returned by schema discovery endpoints."""

    constrained_columns: list[str]
    referred_table: str | None
    referred_columns: list[str]
    referred_schema: str | None = None


class DatabaseIndexMetadataResponse(BaseModel):
    """Index metadata returned by schema discovery endpoints."""

    name: str
    column_names: list[str]
    is_unique: bool


class DatabaseTableMetadataResponse(BaseModel):
    """Table metadata returned by schema discovery endpoints."""

    name: str
    # None for the connection's default schema, so single-schema payloads are
    # unchanged for existing clients.
    schema_name: str | None = None
    columns: list[DatabaseColumnMetadataResponse]
    primary_key_columns: list[str]
    foreign_keys: list[DatabaseForeignKeyMetadataResponse]
    indexes: list[DatabaseIndexMetadataResponse]


class DatabaseSchemaMetadataResponse(BaseModel):
    """Database schema metadata returned by schema discovery endpoints."""

    tables: list[DatabaseTableMetadataResponse]
    snapshot_source: str | None = None
    schema_hash: str | None = None


class DatabaseRoutineParameterMetadataResponse(BaseModel):
    """Routine parameter metadata returned by routine discovery endpoints."""

    name: str | None
    data_type: str | None
    mode: str | None
    ordinal_position: int | None


class DatabaseRoutineMetadataResponse(BaseModel):
    """Stored procedure or function metadata returned by routine discovery endpoints."""

    schema_name: str | None
    name: str
    routine_type: str
    return_type: str | None
    parameters: list[DatabaseRoutineParameterMetadataResponse]


class DatabaseRoutinesMetadataResponse(BaseModel):
    """Database routine metadata returned by routine discovery endpoints."""

    routines: list[DatabaseRoutineMetadataResponse]
    snapshot_source: str | None = None
    routine_hash: str | None = None


class ConnectionFieldCapabilityResponse(BaseModel):
    """Single frontend field definition for a provider connection form."""

    key: str
    label: str
    field_type: str
    required: bool
    secret: bool
    default_value: str | None = None


class LLMProviderCapabilityResponse(BaseModel):
    """Supported LLM provider metadata returned by capability endpoints."""

    provider_type: LLMProviderType
    label: str
    requires_api_key: bool
    supports_custom_base_url: bool
    default_base_url: str | None
    default_model: str | None
    fields: list[ConnectionFieldCapabilityResponse]


class DatabaseProviderCapabilityResponse(BaseModel):
    """Supported database provider metadata returned by capability endpoints."""

    provider_type: DatabaseProviderType
    label: str
    default_port: int | None
    supports_schema_discovery: bool
    supports_routine_discovery: bool
    fields: list[ConnectionFieldCapabilityResponse]


class ProviderCapabilitiesResponse(BaseModel):
    """Supported provider metadata returned for UI configuration forms."""

    llm_providers: list[LLMProviderCapabilityResponse]
    database_providers: list[DatabaseProviderCapabilityResponse]


class SavedReportCreateRequest(BaseModel):
    """Payload for saving an answered question as a reusable report."""

    name: str = Field(min_length=1, max_length=120)
    question: str = Field(min_length=1, max_length=2000)
    database_connection_id: UUID
    generated_sql: str = Field(min_length=1, max_length=20000)
    sql_hash: str | None = Field(default=None, max_length=128)
    visualization: dict[str, object] | None = None


class SavedReportResponse(BaseModel):
    """A saved report returned to the workspace."""

    id: UUID
    workspace_id: UUID
    name: str
    question: str
    database_connection_id: UUID
    generated_sql: str
    sql_hash: str | None
    visualization: dict[str, object] | None
    created_at: datetime
    updated_at: datetime


class SavedReportRunResponse(BaseModel):
    """The fresh result of re-running a saved report."""

    columns: list[str]
    rows: list[dict[str, object]]
    row_count: int
    duration_ms: int


class ReportScheduleCreateRequest(BaseModel):
    """Payload for scheduling a recurring emailed digest of a saved report."""

    saved_report_id: UUID
    frequency: ScheduleFrequency
    hour_utc: int = Field(ge=0, le=23)
    minute_utc: int = Field(default=0, ge=0, le=45, multiple_of=15)
    day_of_week: int | None = Field(default=None, ge=0, le=6)
    day_of_month: int | None = Field(default=None, ge=1, le=28)
    recipients: list[str] = Field(min_length=1, max_length=10)


class ReportScheduleUpdateRequest(BaseModel):
    """Payload for pausing or resuming a report schedule."""

    is_active: bool


class ReportScheduleResponse(BaseModel):
    """A report schedule returned to the workspace."""

    id: UUID
    workspace_id: UUID
    saved_report_id: UUID
    frequency: ScheduleFrequency
    hour_utc: int
    minute_utc: int
    day_of_week: int | None
    day_of_month: int | None
    recipients: list[str]
    is_active: bool
    next_run_at: datetime
    last_run_at: datetime | None
    last_status: ScheduleRunStatus | None
    last_error: str | None
    created_at: datetime
    updated_at: datetime


class DashboardCreateRequest(BaseModel):
    """Payload for creating a dashboard from an ordered set of saved reports."""

    name: str = Field(min_length=1, max_length=120)
    saved_report_ids: list[UUID] = Field(default_factory=list, max_length=50)


class DashboardUpdateRequest(BaseModel):
    """Payload for renaming a dashboard and/or replacing its membership."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    saved_report_ids: list[UUID] | None = Field(default=None, max_length=50)


class DashboardItemResponse(BaseModel):
    """One saved report's membership in a dashboard."""

    saved_report_id: UUID
    position: int


class DashboardResponse(BaseModel):
    """A dashboard returned to the workspace."""

    id: UUID
    workspace_id: UUID
    name: str
    items: list[DashboardItemResponse]
    created_at: datetime
    updated_at: datetime
