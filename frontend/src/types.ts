export type AuthMode = "login" | "register";

/**
 * Global platform role assigned directly to a user. `admin` can read and mutate
 * the platform console; `platform_auditor` is read-only; `user` has no console
 * access. Mirrors `PlatformRole` in the backend `platform.models`.
 */
export type PlatformRole = "admin" | "platform_auditor" | "user";

export type User = {
  id: string;
  email: string;
  full_name: string | null;
  platform_role: PlatformRole;
  is_active: boolean;
  email_verified_at: string | null;
};

export type AuthResponse = {
  access_token: string;
  token_type: "bearer";
  user: User;
  email_verification_required: boolean;
  email_verification_code: string | null;
};

export type EmailVerificationResponse = {
  sent: boolean | null;
  verified: boolean | null;
  email_verification_required: boolean;
  email_verification_code: string | null;
};

export type RegistrationResponse = {
  email_verification_required: boolean;
  email_verification_code: string | null;
};

export type AuthSession = {
  accessToken: string;
  user: User;
};

export type Workspace = {
  id: string;
  name: string;
  slug: string;
  role: WorkspaceRole;
  response_language: ResponseLanguage;
  improvement_telemetry_enabled: boolean;
  llm_schema_sample_sharing_enabled: boolean;
  llm_result_sharing_enabled: boolean;
  query_memory_embedding_sharing_enabled: boolean;
};

export type WorkspaceLlmDataSharingSetting =
  | "llm_schema_sample_sharing_enabled"
  | "llm_result_sharing_enabled"
  | "query_memory_embedding_sharing_enabled";

export type WorkspaceLlmDataSharingSettings = Pick<
  Workspace,
  WorkspaceLlmDataSharingSetting
>;

/** Signal types accepted by the ``/workspaces/{id}/product-signals`` endpoint. */
export type HttpProductSignalType = "followup_chip_click" | "chart_override";

/** Payload for a follow-up-chip click signal. */
export type FollowupChipClickContext = {
  source_message_id: string;
  suggestion_index: number;
  suggestion_length: number;
};

/** Payload for a chart→table override signal. */
export type ChartOverrideContext = {
  source_message_id: string;
  planned_chart_type: string;
  chosen_view: "chart" | "table";
};

/** Language the assistant answers in; "auto" mirrors each question's language. */
export type ResponseLanguage = "auto" | "tr" | "en";

export type WorkspaceRole = "owner" | "admin" | "member";

export type WorkspaceInvitationRole = Exclude<WorkspaceRole, "owner">;

export type WorkspaceInvitationStatus = "pending" | "accepted" | "revoked" | "expired";

export type WorkspaceInvitation = {
  id: string;
  workspace_id: string;
  email: string;
  role: WorkspaceInvitationRole;
  status: WorkspaceInvitationStatus;
  expires_at: string;
  accepted_at: string | null;
  revoked_at: string | null;
  created_at: string;
  updated_at: string;
  invitation_token: string | null;
};

export type WorkspaceInvitationPublic = {
  workspace_id: string;
  workspace_name: string;
  email: string;
  role: WorkspaceInvitationRole;
  status: WorkspaceInvitationStatus;
  expires_at: string;
};

export type WorkspaceInvitationAcceptResponse = {
  workspace: Workspace;
  invitation: WorkspaceInvitation;
};

export type WorkspaceMember = {
  id: string;
  workspace_id: string;
  user_id: string;
  email: string;
  full_name: string | null;
  role: WorkspaceRole;
  created_at: string;
  updated_at: string;
};

export type AuditLog = {
  id: string;
  user_id: string | null;
  workspace_id: string | null;
  event_type: string;
  metadata: Record<string, unknown>;
  created_at: string;
};

export type MetricsTotals = {
  event_count: number;
  succeeded_count: number;
  failed_count: number;
  skipped_count: number;
  success_rate: number | null;
  average_duration_ms: number | null;
  p50_duration_ms: number | null;
  p95_duration_ms: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
};

export type MetricsCount = {
  name: string;
  count: number;
};

export type MetricsOperationSummary = {
  operation_type: string;
  event_count: number;
  succeeded_count: number;
  failed_count: number;
  skipped_count: number;
  average_duration_ms: number | null;
  p50_duration_ms: number | null;
  p95_duration_ms: number | null;
  total_tokens: number | null;
};

export type MetricsModelSummary = {
  provider_type: string | null;
  model: string | null;
  event_count: number;
  average_duration_ms: number | null;
  p50_duration_ms: number | null;
  p95_duration_ms: number | null;
  total_tokens: number | null;
};

export type MetricsDailyUsage = {
  date: string;
  event_count: number;
  average_duration_ms: number | null;
  total_tokens: number | null;
};

export type WorkspaceMetricsSummary = {
  workspace_id: string;
  totals: MetricsTotals;
  status_counts: MetricsCount[];
  operation_counts: MetricsCount[];
  operation_summaries: MetricsOperationSummary[];
  model_summaries: MetricsModelSummary[];
  daily_usage: MetricsDailyUsage[];
};

export type WorkspaceMetricsResetResponse = {
  workspace_id: string;
  deleted_event_count: number;
};

export type MaintenanceRunStatus = {
  id: string;
  task_name: string;
  status: "succeeded" | "failed" | "skipped" | "running";
  started_at: string;
  completed_at: string | null;
  summary: Record<string, unknown>;
  error_code: string | null;
};

export type WorkspaceOperationalStatus = {
  workspace_id: string;
  maintenance_runs: MaintenanceRunStatus[];
};

export type ChatSession = {
  id: string;
  workspace_id: string;
  title: string;
  created_at: string;
  updated_at: string;
};

export type ChatMessage = {
  id: string;
  workspace_id: string;
  chat_session_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
};

export type ChatMessageFeedbackRating = "positive" | "negative" | "neutral";

export type ChatMessageFeedback = {
  id: string;
  workspace_id: string;
  chat_session_id: string;
  chat_message_id: string;
  rating: ChatMessageFeedbackRating;
  reason: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
};

export type ChatQuestionResponse = {
  user_message: ChatMessage;
  assistant_message: ChatMessage;
};

export type ChatSqlRerunResponse = {
  assistant_message: ChatMessage;
};

export type QueryMemoryCandidateStatus = "candidate" | "approved" | "rejected";

export type QueryMemoryReviewFilter =
  | "all"
  | "needs_review"
  | "approval_candidate"
  | "rejection_candidate"
  | "approved_needs_review";

export type QueryMemoryCandidate = {
  id: string;
  workspace_id: string;
  database_connection_id: string;
  user_id: string | null;
  chat_session_id: string | null;
  user_message_id: string | null;
  assistant_message_id: string | null;
  status: QueryMemoryCandidateStatus;
  question: string;
  sql: string;
  sql_hash: string;
  answer: string;
  database_provider_type: DatabaseProviderType;
  schema_hash: string | null;
  confidence: number | null;
  generation_metadata: Record<string, unknown>;
  execution_metadata: Record<string, unknown>;
  review_metadata: Record<string, unknown>;
  feedback_summary: Record<string, unknown>;
  embedding_status: string | null;
  embedding_error_code: string | null;
  created_at: string;
  updated_at: string;
};

export type LlmProviderType = "openai" | "anthropic" | "google" | "groq" | "openai_compatible";

export type DatabaseProviderType = "postgresql" | "mysql" | "sqlite" | "mssql";

export type ConnectionFieldCapability = {
  key: string;
  label: string;
  field_type: string;
  required: boolean;
  secret: boolean;
  default_value: string | null;
};

export type LlmProviderCapability = {
  provider_type: LlmProviderType;
  label: string;
  requires_api_key: boolean;
  supports_custom_base_url: boolean;
  default_base_url: string | null;
  default_model: string | null;
  fields: ConnectionFieldCapability[];
};

export type DatabaseProviderCapability = {
  provider_type: DatabaseProviderType;
  label: string;
  default_port: number | null;
  supports_schema_discovery: boolean;
  supports_routine_discovery: boolean;
  fields: ConnectionFieldCapability[];
};

export type ProviderCapabilities = {
  llm_providers: LlmProviderCapability[];
  database_providers: DatabaseProviderCapability[];
};

export type LlmProviderConnection = {
  id: string;
  workspace_id?: string;
  name: string;
  provider_type: LlmProviderType;
  base_url?: string | null;
  default_model?: string | null;
  is_active: boolean;
  created_at?: string;
  updated_at?: string;
};

export type DatabaseConnection = {
  id: string;
  workspace_id?: string;
  name: string;
  provider_type: DatabaseProviderType;
  database_name?: string;
  host?: string | null;
  port?: number | null;
  username?: string | null;
  ssl_mode?: string | null;
  connection_options?: Record<string, unknown>;
  is_active: boolean;
  access_restricted?: boolean;
  created_at?: string;
  updated_at?: string;
};

export type DatabaseConnectionAccessGrant = {
  user_id: string;
  email: string;
  full_name: string | null;
  granted_at: string;
};

export type DatabaseConnectionAccess = {
  database_connection_id: string;
  access_restricted: boolean;
  grants: DatabaseConnectionAccessGrant[];
};

export type DataAccessPolicyRuleType = "deny_table" | "deny_column";

export type DataAccessPolicyRule = {
  id: string;
  rule_type: DataAccessPolicyRuleType;
  table_name: string;
  /** Empty string for deny_table rules, matching backend storage. */
  column_name: string;
  created_at: string;
};

export type DataAccessPolicyRules = {
  database_connection_id: string;
  rules: DataAccessPolicyRule[];
};

export type ConnectionTestResponse = {
  is_successful: boolean;
  message: string;
};

export type DatabaseColumnMetadata = {
  name: string;
  data_type: string;
  is_nullable: boolean;
  default: string | null;
};

export type DatabaseForeignKeyMetadata = {
  constrained_columns: string[];
  referred_table: string | null;
  referred_columns: string[];
  // Absent/null when the referred table is in the connection's default schema.
  referred_schema?: string | null;
};

export type DatabaseIndexMetadata = {
  name: string;
  column_names: string[];
  is_unique: boolean;
};

export type DatabaseTableMetadata = {
  name: string;
  // Absent/null for the connection's default schema, where tables stay
  // unqualified; any other schema is part of the table's addressable name.
  schema_name?: string | null;
  columns: DatabaseColumnMetadata[];
  primary_key_columns: string[];
  foreign_keys: DatabaseForeignKeyMetadata[];
  indexes: DatabaseIndexMetadata[];
};

export type DatabaseSchemaMetadata = {
  tables: DatabaseTableMetadata[];
  snapshot_source: string | null;
  schema_hash: string | null;
};

export type DatabaseRoutineParameterMetadata = {
  name: string | null;
  data_type: string | null;
  mode: string | null;
  ordinal_position: number | null;
};

export type DatabaseRoutineMetadata = {
  schema_name: string | null;
  name: string;
  routine_type: string;
  return_type: string | null;
  parameters: DatabaseRoutineParameterMetadata[];
};

export type DatabaseRoutinesMetadata = {
  routines: DatabaseRoutineMetadata[];
  snapshot_source: string | null;
  routine_hash: string | null;
};

export type SavedReport = {
  id: string;
  workspace_id: string;
  name: string;
  question: string;
  database_connection_id: string;
  generated_sql: string;
  sql_hash: string | null;
  visualization: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
};

export type SavedReportCreatePayload = {
  name: string;
  question: string;
  database_connection_id: string;
  generated_sql: string;
  sql_hash: string | null;
  visualization: Record<string, unknown> | null;
};

export type SavedReportRunResult = {
  columns: string[];
  rows: Record<string, unknown>[];
  row_count: number;
  duration_ms: number;
};
export type ScheduleFrequency = "daily" | "weekly" | "monthly";
export type ReportSchedule = {
  id: string;
  workspace_id: string;
  saved_report_id: string;
  frequency: ScheduleFrequency;
  hour_utc: number;
  minute_utc: number;
  day_of_week: number | null;
  day_of_month: number | null;
  recipients: string[];
  is_active: boolean;
  next_run_at: string;
  last_run_at: string | null;
  last_status: "success" | "error" | null;
  last_error: string | null;
  created_at: string;
  updated_at: string;
};
export type ReportScheduleCreatePayload = {
  saved_report_id: string;
  frequency: ScheduleFrequency;
  hour_utc: number;
  minute_utc: number;
  day_of_week: number | null;
  day_of_month: number | null;
  recipients: string[];
};

export type DashboardItem = {
  saved_report_id: string;
  position: number;
};

export type Dashboard = {
  id: string;
  workspace_id: string;
  name: string;
  items: DashboardItem[];
  created_at: string;
  updated_at: string;
};

export type DashboardCreatePayload = {
  name: string;
  saved_report_ids: string[];
};

export type DashboardUpdatePayload = {
  name?: string;
  saved_report_ids?: string[];
};

// --- Platform admin console (mirrors platform/admin/schemas.py) ---

export type PlatformOverviewTotals = {
  user_count: number;
  active_user_count: number;
  workspace_count: number;
  database_connection_count: number;
  llm_connection_count: number;
};

export type PlatformDailyUsage = {
  date: string;
  call_count: number;
  input_tokens: number;
  output_tokens: number;
  error_count: number;
};

export type PlatformOperationCount = {
  operation_type: string;
  count: number;
};

export type PlatformSignalCount = {
  signal_type: string;
  count: number;
};

export type PlatformOverview = {
  totals: PlatformOverviewTotals;
  usage_window_days: number;
  daily_usage: PlatformDailyUsage[];
  operation_window_days: number;
  operation_breakdown: PlatformOperationCount[];
  signal_window_days: number;
  signal_breakdown: PlatformSignalCount[];
};

export type PlatformUserSummary = {
  id: string;
  email: string;
  platform_role: PlatformRole;
  is_active: boolean;
  created_at: string;
  last_activity_at: string | null;
  workspace_count: number;
};

export type PlatformUserList = {
  users: PlatformUserSummary[];
  total: number;
  limit: number;
  offset: number;
};

export type PlatformUserMembership = {
  workspace_id: string;
  workspace_name: string;
  role: WorkspaceRole;
};

export type PlatformUserUsageTotals = {
  window_days: number;
  call_count: number;
  input_tokens: number;
  output_tokens: number;
  error_count: number;
};

export type PlatformUserDetail = {
  id: string;
  email: string;
  full_name: string | null;
  platform_role: PlatformRole;
  is_active: boolean;
  created_at: string;
  last_activity_at: string | null;
  memberships: PlatformUserMembership[];
  workspace_count: number;
  chat_session_count: number;
  database_connections_used: number;
  usage: PlatformUserUsageTotals;
};

export type PlatformAuditEvent = {
  id: string;
  event_type: string;
  user_id: string | null;
  workspace_id: string | null;
  created_at: string;
  metadata_summary: Record<string, unknown>;
};

export type PlatformAuditEventList = {
  events: PlatformAuditEvent[];
  total: number;
  limit: number;
  offset: number;
};

export type PlatformMembershipRemoved = {
  workspace_id: string;
  user_id: string;
  role: WorkspaceRole;
  removed: boolean;
};

/** Client-side filters for the platform user list. */
export type PlatformUserListFilters = {
  email?: string;
  is_active?: boolean | null;
  limit?: number;
  offset?: number;
};

/** Client-side filters for the platform audit explorer. */
export type PlatformAuditFilters = {
  user_id?: string;
  workspace_id?: string;
  event_type_prefix?: string;
  start?: string;
  end?: string;
  limit?: number;
  offset?: number;
};
