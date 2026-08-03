from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from sql_assistant.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class PlatformRole(StrEnum):
    """Global platform role assigned directly to a user.

    ``ADMIN`` is the full platform operator (read plus mutate the console).
    ``PLATFORM_AUDITOR`` is a read-only console role: it can view the platform
    overview, users, and audit explorer but cannot mutate anything. ``USER`` is
    an ordinary tenant user with no platform console access at all.
    """

    ADMIN = "admin"
    PLATFORM_AUDITOR = "platform_auditor"
    USER = "user"


class WorkspaceRole(StrEnum):
    """Role assigned to a user inside a workspace."""

    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"


class ChatMessageRole(StrEnum):
    """Role assigned to a persisted chat message."""

    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class ChatMessageFeedbackRating(StrEnum):
    """Explicit user feedback rating for an assistant chat message."""

    POSITIVE = "positive"
    NEGATIVE = "negative"
    NEUTRAL = "neutral"


class QueryMemoryCandidateStatus(StrEnum):
    """Review status for query memory candidates."""

    CANDIDATE = "candidate"
    APPROVED = "approved"
    REJECTED = "rejected"


class QueryMemoryEmbeddingStatus(StrEnum):
    """Embedding lifecycle status for approved query memories."""

    PENDING = "pending"
    EMBEDDED = "embedded"
    FAILED = "failed"


class UsageOperationType(StrEnum):
    """Measured operation type for metrics and evaluation observability."""

    SQL_GENERATION = "sql_generation"
    ANSWER_SYNTHESIS = "answer_synthesis"
    LLM_JUDGE = "llm_judge"
    VISUALIZATION_PLANNER = "visualization_planner"
    EMBEDDING = "embedding"
    FOLLOWUP_SUGGESTIONS = "followup_suggestions"


class UsageEventStatus(StrEnum):
    """Outcome status for a measured usage event."""

    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


class MaintenanceRunStatus(StrEnum):
    """Lifecycle status for a maintenance command run."""

    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


class LLMProviderType(StrEnum):
    """Supported LLM provider families."""

    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    GOOGLE = "google"
    GROQ = "groq"
    OPENAI_COMPATIBLE = "openai_compatible"
    LOCAL = "local"


class DatabaseProviderType(StrEnum):
    """Supported SQL database provider families."""

    POSTGRESQL = "postgresql"
    MYSQL = "mysql"
    MSSQL = "mssql"
    SQLITE = "sqlite"


class ScheduleFrequency(StrEnum):
    """Cadence options for a scheduled report digest."""

    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"


class ScheduleRunStatus(StrEnum):
    """Outcome of the most recent scheduled report delivery."""

    SUCCESS = "success"
    ERROR = "error"


class DataAccessPolicyRuleType(StrEnum):
    """Kind of table/column restriction a data access policy rule expresses."""

    DENY_TABLE = "deny_table"
    DENY_COLUMN = "deny_column"


class ResponseLanguage(StrEnum):
    """Language the assistant answers a workspace's questions in.

    ``auto`` mirrors the language of each user question; ``tr``/``en`` force a
    specific language for the explanation and the generated answer.
    """

    AUTO = "auto"
    TR = "tr"
    EN = "en"


class ProductSignalType(StrEnum):
    """Kind of privacy-safe product-improvement signal recorded for later study.

    Every value is metadata/hash-level (SQL text is permitted for edit and
    repair pairs because generated SQL is already stored in chat message
    metadata today, but result rows are never recorded). The backend service
    is the sole gate that validates each type's payload shape, so the two
    HTTP-safe types (``followup_chip_click`` and ``chart_override``) accept
    only whitelisted fields and the four backend-originated types cannot be
    forged through the ingest endpoint.
    """

    SQL_EDIT_PAIR = "sql_edit_pair"
    CLARIFICATION_OUTCOME = "clarification_outcome"
    FOLLOWUP_CHIP_CLICK = "followup_chip_click"
    CHART_OVERRIDE = "chart_override"
    REPAIR_PAIR = "repair_pair"
    POLICY_DENIAL = "policy_denial"


def enum_values(enum_class: type[StrEnum]) -> list[str]:
    """Return enum values for SQLAlchemy enum storage."""

    return [member.value for member in enum_class]


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Application user that can own or join workspaces."""

    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str | None] = mapped_column(String(255), nullable=True)
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    email_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    platform_role: Mapped[PlatformRole] = mapped_column(
        Enum(PlatformRole, name="platform_role", values_callable=enum_values),
        default=PlatformRole.USER,
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    failed_login_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
    )
    locked_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    memberships: Mapped[list[WorkspaceMember]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
    chat_sessions: Mapped[list[ChatSession]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
    chat_messages: Mapped[list[ChatMessage]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
    chat_message_feedback: Mapped[list[ChatMessageFeedback]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
    query_memory_candidates: Mapped[list[QueryMemoryCandidate]] = relationship(
        back_populates="user",
    )
    refresh_tokens: Mapped[list[RefreshToken]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
    email_verification_codes: Mapped[list[EmailVerificationCode]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
    audit_logs: Mapped[list[AuditLog]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
    usage_events: Mapped[list[UsageEvent]] = relationship(back_populates="user")
    maintenance_runs: Mapped[list[MaintenanceRun]] = relationship(back_populates="user")
    product_signals: Mapped[list[ProductSignal]] = relationship(back_populates="user")


class Workspace(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Tenant boundary for database connections, sessions, and memory."""

    __tablename__ = "workspaces"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    response_language: Mapped[ResponseLanguage] = mapped_column(
        Enum(ResponseLanguage, name="response_language", values_callable=enum_values),
        default=ResponseLanguage.AUTO,
        server_default=ResponseLanguage.AUTO.value,
        nullable=False,
    )
    improvement_telemetry_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )
    llm_schema_sample_sharing_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    llm_result_sharing_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    query_memory_embedding_sharing_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )

    members: Mapped[list[WorkspaceMember]] = relationship(
        back_populates="workspace",
        cascade="all, delete-orphan",
    )
    invitations: Mapped[list[WorkspaceInvitation]] = relationship(
        back_populates="workspace",
        cascade="all, delete-orphan",
        foreign_keys="WorkspaceInvitation.workspace_id",
    )
    chat_sessions: Mapped[list[ChatSession]] = relationship(
        back_populates="workspace",
        cascade="all, delete-orphan",
    )
    chat_messages: Mapped[list[ChatMessage]] = relationship(
        back_populates="workspace",
        cascade="all, delete-orphan",
    )
    chat_message_feedback: Mapped[list[ChatMessageFeedback]] = relationship(
        back_populates="workspace",
        cascade="all, delete-orphan",
    )
    query_memory_candidates: Mapped[list[QueryMemoryCandidate]] = relationship(
        back_populates="workspace",
        cascade="all, delete-orphan",
    )
    query_memory_embeddings: Mapped[list[QueryMemoryEmbedding]] = relationship(
        back_populates="workspace",
        cascade="all, delete-orphan",
    )
    audit_logs: Mapped[list[AuditLog]] = relationship(
        back_populates="workspace",
        cascade="all, delete-orphan",
    )
    usage_events: Mapped[list[UsageEvent]] = relationship(
        back_populates="workspace",
        cascade="all, delete-orphan",
    )
    evaluation_runs: Mapped[list[EvaluationRun]] = relationship(
        back_populates="workspace",
        cascade="all, delete-orphan",
    )
    maintenance_runs: Mapped[list[MaintenanceRun]] = relationship(
        back_populates="workspace",
        cascade="all, delete-orphan",
    )
    llm_provider_connections: Mapped[list[LLMProviderConnection]] = relationship(
        back_populates="workspace",
        cascade="all, delete-orphan",
    )
    database_connections: Mapped[list[DatabaseConnection]] = relationship(
        back_populates="workspace",
        cascade="all, delete-orphan",
    )
    database_schema_snapshots: Mapped[list[DatabaseSchemaSnapshot]] = relationship(
        back_populates="workspace",
        cascade="all, delete-orphan",
    )
    database_routine_snapshots: Mapped[list[DatabaseRoutineSnapshot]] = relationship(
        back_populates="workspace",
        cascade="all, delete-orphan",
    )
    product_signals: Mapped[list[ProductSignal]] = relationship(
        back_populates="workspace",
        cascade="all, delete-orphan",
    )


class WorkspaceMember(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Membership linking a user to a workspace with a workspace role."""

    __tablename__ = "workspace_members"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "user_id",
            name="uq_workspace_members_workspace_id_user_id",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[WorkspaceRole] = mapped_column(
        Enum(WorkspaceRole, name="workspace_role", values_callable=enum_values),
        default=WorkspaceRole.MEMBER,
        nullable=False,
    )

    workspace: Mapped[Workspace] = relationship(back_populates="members")
    user: Mapped[User] = relationship(back_populates="memberships")


class WorkspaceInvitation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Pending or accepted invitation to join a workspace."""

    __tablename__ = "workspace_invitations"
    __table_args__ = (
        Index(
            "uq_workspace_invitations_active_email",
            "workspace_id",
            "email",
            unique=True,
            postgresql_where=text("accepted_at IS NULL AND revoked_at IS NULL"),
            sqlite_where=text("accepted_at IS NULL AND revoked_at IS NULL"),
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    invited_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    accepted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    email: Mapped[str] = mapped_column(String(320), index=True, nullable=False)
    role: Mapped[WorkspaceRole] = mapped_column(
        Enum(WorkspaceRole, name="workspace_role", values_callable=enum_values),
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    workspace: Mapped[Workspace] = relationship(
        back_populates="invitations",
        foreign_keys=[workspace_id],
    )
    invited_by_user: Mapped[User | None] = relationship(
        foreign_keys=[invited_by_user_id],
    )
    accepted_by_user: Mapped[User | None] = relationship(
        foreign_keys=[accepted_by_user_id],
    )


class ChatSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Conversation container scoped to a user and workspace."""

    __tablename__ = "chat_sessions"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)

    workspace: Mapped[Workspace] = relationship(back_populates="chat_sessions")
    user: Mapped[User] = relationship(back_populates="chat_sessions")
    messages: Mapped[list[ChatMessage]] = relationship(
        back_populates="chat_session",
        cascade="all, delete-orphan",
    )
    message_feedback: Mapped[list[ChatMessageFeedback]] = relationship(
        back_populates="chat_session",
        cascade="all, delete-orphan",
    )
    query_memory_candidates: Mapped[list[QueryMemoryCandidate]] = relationship(
        back_populates="chat_session",
    )
    usage_events: Mapped[list[UsageEvent]] = relationship(back_populates="chat_session")


class ChatMessage(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Persisted message inside a user-owned workspace chat session."""

    __tablename__ = "chat_messages"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    chat_session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    role: Mapped[ChatMessageRole] = mapped_column(
        Enum(ChatMessageRole, name="chat_message_role", values_callable=enum_values),
        nullable=False,
    )
    content: Mapped[str] = mapped_column(String(12000), nullable=False)
    metadata_json: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)

    workspace: Mapped[Workspace] = relationship(back_populates="chat_messages")
    chat_session: Mapped[ChatSession] = relationship(back_populates="messages")
    user: Mapped[User] = relationship(back_populates="chat_messages")
    feedback: Mapped[list[ChatMessageFeedback]] = relationship(
        back_populates="chat_message",
        cascade="all, delete-orphan",
    )


class ChatMessageFeedback(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Explicit feedback from a user for one assistant message."""

    __tablename__ = "chat_message_feedback"
    __table_args__ = (
        UniqueConstraint(
            "chat_message_id",
            "user_id",
            name="uq_chat_message_feedback_chat_message_id_user_id",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    chat_session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    chat_message_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chat_messages.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    rating: Mapped[ChatMessageFeedbackRating] = mapped_column(
        Enum(
            ChatMessageFeedbackRating,
            name="chat_message_feedback_rating",
            values_callable=enum_values,
        ),
        nullable=False,
    )
    reason: Mapped[str | None] = mapped_column(String(120), nullable=True)
    metadata_json: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)

    workspace: Mapped[Workspace] = relationship(back_populates="chat_message_feedback")
    chat_session: Mapped[ChatSession] = relationship(back_populates="message_feedback")
    chat_message: Mapped[ChatMessage] = relationship(back_populates="feedback")
    user: Mapped[User] = relationship(back_populates="chat_message_feedback")


class RefreshToken(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Opaque refresh token record stored as a hash."""

    __tablename__ = "refresh_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped[User] = relationship(back_populates="refresh_tokens")


class EmailVerificationCode(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One-time email verification code stored as a hash."""

    __tablename__ = "email_verification_codes"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    code_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempt_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
    )

    user: Mapped[User] = relationship(back_populates="email_verification_codes")


class AuditLog(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Append-only audit event scoped to a user and optional workspace."""

    __tablename__ = "audit_logs"

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workspaces.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    metadata_json: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)

    user: Mapped[User | None] = relationship(back_populates="audit_logs")
    workspace: Mapped[Workspace | None] = relationship(back_populates="audit_logs")


class LLMProviderConnection(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Encrypted LLM provider credentials scoped to a workspace."""

    __tablename__ = "llm_provider_connections"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "name",
            name="uq_llm_provider_connections_workspace_id_name",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    provider_type: Mapped[LLMProviderType] = mapped_column(
        Enum(LLMProviderType, name="llm_provider_type", values_callable=enum_values),
        nullable=False,
    )
    encrypted_api_key: Mapped[str] = mapped_column(String(2048), nullable=False)
    base_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    default_model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)

    workspace: Mapped[Workspace] = relationship(back_populates="llm_provider_connections")
    usage_events: Mapped[list[UsageEvent]] = relationship(back_populates="llm_provider_connection")


class DatabaseConnection(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Encrypted database connection settings scoped to a workspace.

    Per-connection member access uses an explicit restriction marker plus a
    grant table so the "unrestricted = everyone" default is unambiguous:

    * ``access_restricted`` is ``False`` by default. While it is ``False`` the
      connection behaves exactly as before — every workspace member can see it
      and query through it, regardless of any ``member_access_grants`` rows.
    * When ``access_restricted`` is ``True`` the connection is visible and
      usable only by workspace owners/admins (always) and by the members named
      in ``member_access_grants``. Non-granted members are treated as if the
      connection does not exist (404 / absent from lists), so restriction never
      leaks the connection's existence.

    Grant rows are retained when a connection is un-restricted (they are simply
    inert until it is restricted again), so toggling restriction on and off does
    not silently discard the curated access list.
    """

    __tablename__ = "database_connections"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "name",
            name="uq_database_connections_workspace_id_name",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    provider_type: Mapped[DatabaseProviderType] = mapped_column(
        Enum(DatabaseProviderType, name="database_provider_type", values_callable=enum_values),
        nullable=False,
    )
    host: Mapped[str | None] = mapped_column(String(255), nullable=True)
    port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    database_name: Mapped[str] = mapped_column(String(255), nullable=False)
    username: Mapped[str | None] = mapped_column(String(255), nullable=True)
    encrypted_password: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    ssl_mode: Mapped[str | None] = mapped_column(String(80), nullable=True)
    connection_options_json: Mapped[dict[str, object]] = mapped_column(
        JSON,
        default=dict,
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    access_restricted: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )

    workspace: Mapped[Workspace] = relationship(back_populates="database_connections")
    member_access_grants: Mapped[list[DatabaseConnectionMemberAccess]] = relationship(
        back_populates="database_connection",
        cascade="all, delete-orphan",
    )
    schema_snapshots: Mapped[list[DatabaseSchemaSnapshot]] = relationship(
        back_populates="database_connection",
        cascade="all, delete-orphan",
    )
    routine_snapshots: Mapped[list[DatabaseRoutineSnapshot]] = relationship(
        back_populates="database_connection",
        cascade="all, delete-orphan",
    )
    query_memory_candidates: Mapped[list[QueryMemoryCandidate]] = relationship(
        back_populates="database_connection",
        cascade="all, delete-orphan",
    )
    query_memory_embeddings: Mapped[list[QueryMemoryEmbedding]] = relationship(
        back_populates="database_connection",
        cascade="all, delete-orphan",
    )
    usage_events: Mapped[list[UsageEvent]] = relationship(back_populates="database_connection")


class DatabaseConnectionMemberAccess(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A single member's grant to a restricted database connection.

    A row here only matters while the referenced ``DatabaseConnection`` has
    ``access_restricted`` set to ``True``: it names one workspace member who may
    see and query through the otherwise-restricted connection. Owners and admins
    always have access and never need a row here. The unique constraint keeps a
    member's grant idempotent.
    """

    __tablename__ = "database_connection_member_access"
    __table_args__ = (
        UniqueConstraint(
            "database_connection_id",
            "user_id",
            name="uq_database_connection_member_access_connection_id_user_id",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    database_connection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("database_connections.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    database_connection: Mapped[DatabaseConnection] = relationship(
        back_populates="member_access_grants"
    )
    user: Mapped[User] = relationship()


class DataAccessPolicyRule(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One table- or column-level restriction on a database connection.

    Rules are deny-based and apply to workspace members only: owners and
    admins always bypass them. ``deny_table`` rules block any query that reads
    the named table; ``deny_column`` rules block any query that reads the named
    column of that table (including via ``SELECT *`` expansion). Table and
    column names are stored lowercase so matching is case-insensitive, and
    ``column_name`` is the empty string (never NULL) for table rules so the
    uniqueness constraint stays airtight across both rule types. Enforcement
    is fail-closed: queries whose references cannot be fully resolved against
    the schema snapshot are rejected whenever any rule exists for the
    connection.
    """

    __tablename__ = "data_access_policy_rules"
    __table_args__ = (
        UniqueConstraint(
            "database_connection_id",
            "rule_type",
            "table_name",
            "column_name",
            name="uq_data_access_policy_rules_connection_rule_table_column",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    database_connection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("database_connections.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    rule_type: Mapped[DataAccessPolicyRuleType] = mapped_column(
        Enum(
            DataAccessPolicyRuleType,
            name="data_access_policy_rule_type",
            values_callable=enum_values,
        ),
        nullable=False,
    )
    table_name: Mapped[str] = mapped_column(String(255), nullable=False)
    column_name: Mapped[str] = mapped_column(
        String(255), nullable=False, default="", server_default=""
    )

    database_connection: Mapped[DatabaseConnection] = relationship()


class UsageEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Secretless usage and latency metric for one measured operation."""

    __tablename__ = "usage_events"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    chat_session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    llm_provider_connection_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("llm_provider_connections.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    database_connection_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("database_connections.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    model: Mapped[str | None] = mapped_column(String(200), index=True, nullable=True)
    operation_type: Mapped[UsageOperationType] = mapped_column(
        Enum(UsageOperationType, name="usage_operation_type", values_callable=enum_values),
        index=True,
        nullable=False,
    )
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[UsageEventStatus] = mapped_column(
        Enum(UsageEventStatus, name="usage_event_status", values_callable=enum_values),
        index=True,
        nullable=False,
    )
    error_code: Mapped[str | None] = mapped_column(String(120), nullable=True)
    metadata_json: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)

    workspace: Mapped[Workspace] = relationship(back_populates="usage_events")
    user: Mapped[User | None] = relationship(back_populates="usage_events")
    chat_session: Mapped[ChatSession | None] = relationship(back_populates="usage_events")
    llm_provider_connection: Mapped[LLMProviderConnection | None] = relationship(
        back_populates="usage_events"
    )
    database_connection: Mapped[DatabaseConnection | None] = relationship(
        back_populates="usage_events"
    )


class EvaluationRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Secretless benchmark report scoped to a workspace."""

    __tablename__ = "evaluation_runs"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    benchmark_type: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    dataset_name: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    provider_type: Mapped[str | None] = mapped_column(String(80), index=True, nullable=True)
    model: Mapped[str | None] = mapped_column(String(200), index=True, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    status: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    summary_json: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)
    report_json: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)

    workspace: Mapped[Workspace] = relationship(back_populates="evaluation_runs")


class MaintenanceRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Secretless status record for one maintenance command run."""

    __tablename__ = "maintenance_runs"

    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    task_name: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    status: Mapped[MaintenanceRunStatus] = mapped_column(
        Enum(
            MaintenanceRunStatus,
            name="maintenance_run_status",
            values_callable=enum_values,
        ),
        index=True,
        nullable=False,
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    summary_json: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)
    metadata_json: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(120), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(240), nullable=True)

    workspace: Mapped[Workspace | None] = relationship(back_populates="maintenance_runs")
    user: Mapped[User | None] = relationship(back_populates="maintenance_runs")


class DatabaseSchemaSnapshot(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Cached schema metadata snapshot for a workspace database connection."""

    __tablename__ = "database_schema_snapshots"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    database_connection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("database_connections.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    schema_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    table_count: Mapped[int] = mapped_column(Integer, nullable=False)
    schema_json: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)

    workspace: Mapped[Workspace] = relationship(back_populates="database_schema_snapshots")
    database_connection: Mapped[DatabaseConnection] = relationship(
        back_populates="schema_snapshots"
    )


class DatabaseRoutineSnapshot(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Cached routine metadata snapshot for a workspace database connection."""

    __tablename__ = "database_routine_snapshots"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    database_connection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("database_connections.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    routine_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    routine_count: Mapped[int] = mapped_column(Integer, nullable=False)
    routines_json: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)

    workspace: Mapped[Workspace] = relationship(back_populates="database_routine_snapshots")
    database_connection: Mapped[DatabaseConnection] = relationship(
        back_populates="routine_snapshots"
    )


class QueryMemoryCandidate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Candidate question-to-SQL memory captured from successful chat queries."""

    __tablename__ = "query_memory_candidates"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "database_connection_id",
            "question_hash",
            "sql_hash",
            name="uq_query_memory_candidates_workspace_db_question_sql",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    database_connection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("database_connections.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    chat_session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    user_message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("chat_messages.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    assistant_message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("chat_messages.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    status: Mapped[QueryMemoryCandidateStatus] = mapped_column(
        Enum(
            QueryMemoryCandidateStatus,
            name="query_memory_candidate_status",
            values_callable=enum_values,
        ),
        default=QueryMemoryCandidateStatus.CANDIDATE,
        nullable=False,
    )
    question: Mapped[str] = mapped_column(String(12000), nullable=False)
    question_hash: Mapped[str] = mapped_column(
        String(64),
        index=True,
        nullable=False,
    )
    sql: Mapped[str] = mapped_column(String(12000), nullable=False)
    sql_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    answer: Mapped[str] = mapped_column(String(12000), nullable=False)
    database_provider_type: Mapped[DatabaseProviderType] = mapped_column(
        Enum(DatabaseProviderType, name="database_provider_type", values_callable=enum_values),
        nullable=False,
    )
    schema_hash: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    generation_metadata_json: Mapped[dict[str, object]] = mapped_column(
        JSON,
        default=dict,
        server_default=text("'{}'"),
        nullable=False,
    )
    execution_metadata_json: Mapped[dict[str, object]] = mapped_column(
        JSON,
        default=dict,
        server_default=text("'{}'"),
        nullable=False,
    )
    review_metadata_json: Mapped[dict[str, object]] = mapped_column(
        JSON,
        default=dict,
        server_default=text("'{}'"),
        nullable=False,
    )

    workspace: Mapped[Workspace] = relationship(back_populates="query_memory_candidates")
    database_connection: Mapped[DatabaseConnection] = relationship(
        back_populates="query_memory_candidates"
    )
    user: Mapped[User | None] = relationship(back_populates="query_memory_candidates")
    chat_session: Mapped[ChatSession | None] = relationship(
        back_populates="query_memory_candidates"
    )
    user_message: Mapped[ChatMessage | None] = relationship(
        foreign_keys=[user_message_id],
    )
    assistant_message: Mapped[ChatMessage | None] = relationship(
        foreign_keys=[assistant_message_id],
    )
    embedding: Mapped[QueryMemoryEmbedding | None] = relationship(
        back_populates="query_memory_candidate",
        cascade="all, delete-orphan",
    )


class QueryMemoryEmbedding(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Embedding record used to retrieve approved query memories."""

    __tablename__ = "query_memory_embeddings"
    __table_args__ = (
        UniqueConstraint(
            "query_memory_candidate_id",
            name="uq_query_memory_embeddings_query_memory_candidate_id",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    database_connection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("database_connections.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    query_memory_candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("query_memory_candidates.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    embedding_text: Mapped[str] = mapped_column(String(12000), nullable=False)
    embedding_json: Mapped[list[float]] = mapped_column(
        JSON,
        default=list,
        server_default=text("'[]'"),
        nullable=False,
    )
    embedding_provider_type: Mapped[str | None] = mapped_column(String(80), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(255), nullable=True)
    embedding_dimensions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[QueryMemoryEmbeddingStatus] = mapped_column(
        Enum(
            QueryMemoryEmbeddingStatus,
            name="query_memory_embedding_status",
            values_callable=enum_values,
        ),
        default=QueryMemoryEmbeddingStatus.PENDING,
        nullable=False,
    )
    error_code: Mapped[str | None] = mapped_column(String(120), nullable=True)

    workspace: Mapped[Workspace] = relationship(back_populates="query_memory_embeddings")
    database_connection: Mapped[DatabaseConnection] = relationship(
        back_populates="query_memory_embeddings"
    )
    query_memory_candidate: Mapped[QueryMemoryCandidate] = relationship(back_populates="embedding")


class SavedReport(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A reusable question + its generated SQL, re-runnable on demand.

    Stores the generated SQL so a report re-executes deterministically (no LLM
    call) against the same database connection. The seed for scheduled reports.
    """

    __tablename__ = "saved_reports"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "name",
            name="uq_saved_reports_workspace_id_name",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    database_connection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("database_connections.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    question: Mapped[str] = mapped_column(String(2000), nullable=False)
    generated_sql: Mapped[str] = mapped_column(Text, nullable=False)
    sql_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    visualization_json: Mapped[dict[str, object] | None] = mapped_column(JSON, nullable=True)


class ReportSchedule(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A recurring email delivery of a saved report's results.

    The web app never runs schedules itself: an external cron invokes the
    ``sql-assistant-run-scheduled-reports`` command, which finds schedules whose
    ``next_run_at`` has passed, re-runs the saved report read-only, emails the
    digest to the recipients, and advances ``next_run_at`` to the next slot.
    """

    __tablename__ = "report_schedules"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    saved_report_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("saved_reports.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    frequency: Mapped[ScheduleFrequency] = mapped_column(
        Enum(ScheduleFrequency, name="schedule_frequency", values_callable=enum_values),
        nullable=False,
    )
    hour_utc: Mapped[int] = mapped_column(Integer, nullable=False)
    minute_utc: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    day_of_week: Mapped[int | None] = mapped_column(Integer, nullable=True)
    day_of_month: Mapped[int | None] = mapped_column(Integer, nullable=True)
    recipients_json: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    next_run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False
    )
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_status: Mapped[ScheduleRunStatus | None] = mapped_column(
        Enum(ScheduleRunStatus, name="schedule_run_status", values_callable=enum_values),
        nullable=True,
    )
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)


class Dashboard(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A named, ordered collection of saved reports shown together as a grid.

    The dashboard owns only membership and order; each member report is still
    re-run on demand against its own connection, so a dashboard never stores
    stale results.
    """

    __tablename__ = "dashboards"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "name",
            name="uq_dashboards_workspace_id_name",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)

    items: Mapped[list[DashboardItem]] = relationship(
        back_populates="dashboard",
        cascade="all, delete-orphan",
        order_by="DashboardItem.position",
    )


class DashboardItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One saved report's membership in a dashboard, with its display order."""

    __tablename__ = "dashboard_items"
    __table_args__ = (
        UniqueConstraint(
            "dashboard_id",
            "saved_report_id",
            name="uq_dashboard_items_dashboard_id_saved_report_id",
        ),
    )

    dashboard_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dashboards.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    saved_report_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("saved_reports.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    dashboard: Mapped[Dashboard] = relationship(back_populates="items")


class ProductSignal(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One captured privacy-safe product-improvement signal.

    Rows here are metadata/hash-level only (SQL text is permitted for edit and
    repair pairs because generated SQL is already persisted in chat message
    metadata today, but no result rows are ever recorded). The service layer's
    per-type payload builders are the sole source of ``payload_json`` shapes;
    the HTTP ingest endpoint only accepts the two frontend-originated types.
    """

    __tablename__ = "product_signals"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    signal_type: Mapped[ProductSignalType] = mapped_column(
        Enum(ProductSignalType, name="product_signal_type", values_callable=enum_values),
        index=True,
        nullable=False,
    )
    payload_json: Mapped[dict[str, object]] = mapped_column(
        JSON,
        default=dict,
        server_default=text("'{}'"),
        nullable=False,
    )

    workspace: Mapped[Workspace] = relationship(back_populates="product_signals")
    user: Mapped[User | None] = relationship(back_populates="product_signals")
