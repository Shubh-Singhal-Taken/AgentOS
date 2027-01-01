/** Types shared by the backend envelope, the main process and the renderer. Keep in sync with backend/agentos. */
export interface ApiError {
  class: string
  message: string
}

export interface ApiResult<T> {
  ok: boolean
  data?: T
  error?: ApiError
}

export type HttpMethod = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'

export interface ApiRequest {
  method: HttpMethod
  path: string
  body?: unknown
  profileId?: string
}

export interface HealthData {
  status: string
  version: string
}

export type Role = 'admin' | 'member' | 'auditor'
export type RiskTier = 'read' | 'write' | 'high_impact' | 'blocked'
export type AgentName = 'communication' | 'scheduler' | 'file_data' | 'research' | 'memory'
export type RunStatus =
  | 'CREATED'
  | 'PLANNING'
  | 'CLARIFYING'
  | 'PLAN_READY'
  | 'QUEUED'
  | 'RUNNING'
  | 'WAITING_FOR_APPROVAL'
  | 'RETRYING'
  | 'SUCCEEDED'
  | 'PARTIALLY_SUCCEEDED'
  | 'FAILED'
  | 'CANCELLED'

export interface Profile {
  profile_id: string
  display_name: string
  role: Role
  created_at: string
}

export type StepStatus =
  | 'pending'
  | 'running'
  | 'retrying'
  | 'awaiting_approval'
  | 'approved'
  | 'executing'
  | 'succeeded'
  | 'failed'
  | 'skipped'
  | 'rejected'
  | 'expired'
  | 'cancelled'

export interface StepError {
  class: string
  message: string
}

export interface PlanStep {
  key: string
  title: string
  agent: AgentName
  tool: string | null
  args: Record<string, unknown>
  depends_on: string[]
  expected_outcome: string
  risk_tier: RiskTier
  requires_approval: boolean
  status: StepStatus
  summary: string | null
  verification: string | null
  error: StepError | null
  attempts: number
  started_at: string | null
  finished_at: string | null
  /** Set on a replacement step added by automatic replanning. */
  replan_id?: string | null
  /** Set on an original step that a replan replaced; it stays visible as history. */
  superseded_by?: string | null
  /** Present on a single run (GET /api/runs/{id}); left out of run lists. */
  output?: unknown
}

export interface Replan {
  attempt_id: string
  attempt: number
  trigger_step_key: string
  status: string
  reason: string
  affected_keys: string[]
  replacement_keys: string[]
  error: StepError | null
  created_at: string
  finished_at: string | null
}

export interface RunResources {
  limits: { active_time_seconds: number; tool_calls: number; total_tokens: number | null }
  usage: {
    active_time_ms: number
    tool_calls: number
    input_tokens: number | null
    output_tokens: number | null
    total_tokens: number | null
    llm_calls: number
    token_usage_available: boolean
    replans: number
  }
  limit_reason: string | null
  queue_requested_at: string | null
}

export interface FinalReport {
  status: RunStatus
  headline: string
  counts: Record<string, number>
  actions: {
    key: string
    title: string
    tool: string
    app: string
    status: StepStatus
    summary: string | null
    verification: string | null
  }[]
  results: { key: string; title: string; text: string }[]
  not_done: { key: string; title: string; status: StepStatus; reason: string | null }[]
}

export interface Run {
  run_id: string
  profile_id: string
  goal_text: string
  status: RunStatus
  summary: string | null
  clarifying_question: string | null
  clarifications: { question: string; answer: string }[]
  steps: PlanStep[]
  errors: string[]
  error_class: string | null
  created_at: string
  updated_at: string
  final_report: FinalReport | null
  started_at: string | null
  finished_at: string | null
  missing_connectors: string[]
  replans?: Replan[]
  resources?: RunResources
  /** Why a resource limit stopped the run (for example active_time or tool_calls), or null. */
  limit_reason?: string | null
}

export type ApprovalStatus = 'pending' | 'approved' | 'rejected' | 'expired' | 'invalidated'

export interface ApprovalPayload {
  tool: string
  args: Record<string, unknown>
  step: string
  title: string
  agent: AgentName
  app: string
  risk_tier: RiskTier
}

export interface Approval {
  approval_id: string
  run_id: string
  step_key: string
  tool: string
  payload: ApprovalPayload
  payload_hash: string
  status: ApprovalStatus
  requested_at: string
  expires_at: string
  decided_at: string | null
  decided_by: string | null
  reason: string | null
  edited_from: string | null
  /** Set when this request was asked again for an expired one with the identical payload. */
  reissued_from?: string | null
  goal_text: string
}

export type Decision = 'approve' | 'reject' | 'edit'

export interface DecisionRequest {
  profileId: string
  approvalId: string
  decision: Decision
  payloadHash: string
  reason?: string
  args?: Record<string, unknown>
}

export interface Connector {
  name: string
  label: string
  ready: boolean
  detail: string
  tools: string[]
  /** True for apps that can be connected from the Integrations screen (Google, Slack, Discord). */
  can_connect: boolean
  /** Google and Slack: the permissions AgentOS asks for. Google only: the account and the OAuth client file. */
  scopes?: string[]
  account?: string | null
  client_path?: string | null
  /** GitHub only, while a device sign-in waits: the code to enter and where to enter it. */
  user_code?: string | null
  verification_uri?: string | null
}

export interface ToolInfo {
  name: string
  agent: AgentName
  connector: string
  risk: RiskTier
  description: string
}

export interface RunRating {
  rating: 'up' | 'down'
  note: string
}

export interface Recommendation {
  goal_text: string
  /** Stable key of the goal group, used to dismiss or snooze it. */
  goal_key: string
  runs: number
  last_at: string
  /** How similar goals were grouped: by meaning (local model) or by shared words. */
  matched_by: 'meaning' | 'words'
  /** When the goal is usually run, in local time. Due goals come first in the list. */
  pattern?: TimePattern
}

export interface TimePattern {
  weekday: string | null
  part_of_day: 'morning' | 'afternoon' | 'evening' | 'night' | null
  /** Today and this part of the day match the pattern, and the goal has not run yet today. */
  due_now: boolean
  /** e.g. "You usually run this on Fridays in the morning." Empty when there is no pattern. */
  reason: string
}

export interface ToolMinutes {
  tool: string
  steps: number
  minutes_each: number
  minutes: number
}

/** The person's last seven days. Only verified steps count; the minutes are an estimate they can tune. */
export interface WeekStats {
  period: { start: string; end: string; days: number }
  runs: { succeeded: number; partly_succeeded: number; failed: number; total: number }
  steps_automated: number
  approvals_given: number
  estimated_minutes_saved: number
  by_tool: ToolMinutes[]
  is_estimate: true
  /** How the estimate is worked out, for the tooltip. */
  method: string
}

/** 'preparing' while the backend is still planning it; final records replace it with the same `at`. */
export type BriefOutcome = 'preparing' | 'auto_ran' | 'needs_review' | 'failed'

export interface BriefRecord {
  /** Local date the brief was for, YYYY-MM-DD. */
  date: string
  run_id: string | null
  thread_id: string | null
  outcome: BriefOutcome
  /** Why it did not run by itself, or why it failed. */
  note: string
  at: string
  trigger: 'schedule' | 'manual'
}

export interface BriefState {
  enabled: boolean
  /** Local time, HH:MM. */
  time: string
  last: BriefRecord | null
}

export type MemoryStatus = 'active' | 'suggested'

export interface MemoryVersion {
  version_id: string
  type: MemoryType
  content: string
  change: 'updated' | 'restored'
  saved_at: string
}

export interface MemoryUsage {
  run_id: string
  used_at: string
  goal_text: string
  status: string
}

export interface RunMemoryUse {
  item_id: string
  type: string
  /** Left out when an Admin or Auditor reviews another profile's run. */
  content?: string
  forgotten: boolean
}

export interface TeamMember {
  member_id: string
  name: string
  role: string
  email: string | null
  handle: string | null
  timezone: string | null
  reports_to: string | null
  created_at: string
  updated_at: string
}

export type TeamMemberInput = Pick<TeamMember, 'name' | 'role' | 'email' | 'handle' | 'timezone' | 'reports_to'>

/** Contextual memory: a conversation on the Home screen or in the hotkey overlay. Turns expire after 7 days. */
export type ThreadSurface = 'home' | 'overlay'
export type TurnRole = 'user' | 'agent'
export type ContextChipKind = 'window' | 'selection' | 'clipboard' | 'file'

/** Something captured when the overlay opened. The backend keeps only a short excerpt (500 characters). */
export interface ContextChip {
  kind: ContextChipKind
  text: string
}

export interface Thread {
  thread_id: string
  surface: ThreadSurface
  title: string | null
  created_at: string
  last_active_at: string
  turn_count: number
}

export interface Turn {
  turn_id: string
  thread_id: string
  seq: number
  role: TurnRole
  content: string
  /** The run this turn started or reports on; null once that run is deleted. */
  run_id: string | null
  context: ContextChip[]
  created_at: string
}

export interface ThreadDetail {
  thread: Thread
  turns: Turn[]
}

export interface NewTurn {
  role: TurnRole
  content: string
  run_id?: string
  context?: ContextChip[]
}

/** A run started from a conversation, with the user turn that started it. */
export type ThreadRun = Run & { thread_turn: Turn | null }

export interface PolicyVersion {
  version: number
  policy: { overrides: Record<string, RiskTier>; approval_expiry_minutes: number }
  changed_by: string | null
  changed_at: string
  restored_from: number | null
}

export interface AuditFilters {
  runId?: string
  /** Prefix such as "approval." */
  eventType?: string
  /** Prefix such as "agent:" or "profile:<id>" */
  actor?: string
  /** Payload status or decision, such as failed or approved. */
  outcome?: string
  text?: string
  limit?: number
}

export type MemoryType = 'preference' | 'project' | 'team' | 'episode' | 'feedback'

export interface MemoryItem {
  item_id: string
  type: MemoryType
  content: string
  /** "manual" (added on the Memory screen) or "run:<run id>" (saved by an agent during that run). */
  source: string | null
  created_at: string
  updated_at: string
  /** An agent's suggestion is not used until its owner confirms it. */
  status?: MemoryStatus
}

export interface AuditEvent {
  seq: number
  event_id: string
  ts: string
  /** profile:<id>, agent:<name>, supervisor, system or setup. */
  actor: string
  profile_id: string | null
  run_id: string | null
  event_type: string
  /** Secrets are redacted by the backend before an event is written. */
  payload: Record<string, unknown>
  prev_hash: string
  hash: string
}

export interface ChainCheck {
  verified: boolean
  events: number
  first_bad_seq: number | null
}

export type FileScopeMode = 'selected_folders' | 'user_folders' | 'whole_pc'

export interface KeyStatus {
  name: string
  purpose: string
  /** Where the key comes from; the value itself never leaves the backend. */
  source: 'stored' | 'env' | null
}

export interface ProviderOption {
  id: string
  label: string
  default_model: string
  key_name: string | null
}

export interface PolicyTool {
  name: string
  connector: string
  description: string
  default: RiskTier
  effective: RiskTier
}

export interface SettingsData {
  can_edit: boolean
  llm: LlmStatus & {
    models_folder: string
    /** The endpoint in use (OpenAI-compatible only); never contains a key. */
    base_url: string
    saved: { provider: string; model: string; base_url: string } | null
    providers: ProviderOption[]
    /** Backup models saved in Settings, in the order they are tried. */
    saved_fallbacks: BackupModel[]
    max_fallbacks: number
    /** Every AI model, in the order it is tried (each when the ones before it cannot answer). */
    saved_models: BackupModel[]
    max_models: number
  }
  keys: KeyStatus[]
  file_scope: { mode: FileScopeMode; folders: string[] }
  file_scope_chosen: boolean
  has_started_run: boolean
  policy: {
    /** Number of the current saved policy version, or null before the first save. */
    version?: number | null
    approval_expiry_minutes: number
    min_expiry_minutes: number
    max_expiry_minutes: number
    tools: PolicyTool[]
  }
}

export interface SettingsChange {
  note: string | null
  settings: SettingsData
}

export interface NotifyRequest {
  title: string
  body: string
  /** The approval request this notification is about. Clicking the notification opens it in the Approval Center. */
  approvalId?: string
}

export interface LlmStatus {
  drive_notice?: string | null
  provider: string
  label: string
  model: string
  configured: boolean
  /** Why the model cannot be used yet (missing key, model or endpoint), or null when it is ready. */
  problem: string | null
  key_name: string | null
  is_cloud: boolean
  privacy_note: string | null
  /** False when the chosen model cannot be used but a backup can (then `configured` is still true). */
  primary_ready?: boolean
  /** Backup models tried in order when the chosen one cannot answer, with their own status. */
  fallbacks?: BackupModelStatus[]
  /** Saved cloud backups left out because the chosen model runs on this computer. */
  fallbacks_skipped?: number
  /** Each model's own status, in the order the models are tried. */
  models?: ModelStatus[]
}

export interface ModelStatus extends Omit<LlmStatus, 'fallbacks' | 'fallbacks_skipped' | 'primary_ready' | 'models' | 'drive_notice'> {
  base_url: string
  /** A cloud model after a model on this computer: not used, so goals stay on this device. */
  skipped: boolean
}

export interface BackupModelStatus extends Omit<LlmStatus, 'fallbacks' | 'fallbacks_skipped' | 'primary_ready'> {
  base_url: string
}

export interface BackupModel {
  provider: string
  model: string
  base_url: string
}

/** The only API the renderer can reach (exposed by the preload script as window.agentos). */
export interface AgentOsBridge {
  health: () => Promise<ApiResult<HealthData>>
  api: <T>(request: ApiRequest) => Promise<ApiResult<T>>
  /** Approval decisions. "approve" first shows a native confirmation dialog in the main process. */
  decide: (request: DecisionRequest) => Promise<ApiResult<Approval>>
  /** A Windows notification (for example, a new approval request). */
  notify: (request: NotifyRequest) => Promise<void>
  /** Calls `listener` with an approval ID when a person clicks an approval notification in Windows. Returns a function
   * that stops listening. */
  onOpenApproval: (listener: (approvalId: string) => void) => () => void
  /** From the overlay: hide it and show this run in the main window. Ignored when sent from any other window. */
  openRun: (runId: string) => Promise<void>
  /** In the main window: calls `listener` with a run ID the overlay asked to open. Returns a function that stops
   * listening. */
  onOpenRun: (listener: (runId: string) => void) => () => void
  /** In the overlay: what was captured when it was last summoned. The ID changes with every summons. */
  overlayContext: () => Promise<OverlayContext>
}

/** Context read when the overlay was summoned (window, selection, clipboard), shown as removable chips. */
export interface OverlayContext {
  id: number
  chips: ContextChip[]
}
