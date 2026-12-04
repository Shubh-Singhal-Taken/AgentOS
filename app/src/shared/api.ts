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
  /** Present on a single run (GET /api/runs/{id}); left out of run lists. */
  output?: unknown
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
  /** True for apps that can be connected from the Integrations screen (Google, Discord). */
  can_connect: boolean
  /** Google only: the permissions AgentOS asks for, the signed-in account and the OAuth client file in use. */
  scopes?: string[]
  account?: string | null
  client_path?: string | null
}

export interface ToolInfo {
  name: string
  agent: AgentName
  connector: string
  risk: RiskTier
  description: string
}

export interface NotifyRequest {
  title: string
  body: string
}

export interface LlmStatus {
  provider: string
  label: string
  model: string
  configured: boolean
  /** Why the model cannot be used yet (missing key, model or endpoint), or null when it is ready. */
  problem: string | null
  key_name: string | null
  is_cloud: boolean
  privacy_note: string | null
}

/** The only API the renderer can reach (exposed by the preload script as window.agentos). */
export interface AgentOsBridge {
  health: () => Promise<ApiResult<HealthData>>
  api: <T>(request: ApiRequest) => Promise<ApiResult<T>>
  /** Approval decisions. "approve" first shows a native confirmation dialog in the main process. */
  decide: (request: DecisionRequest) => Promise<ApiResult<Approval>>
  /** A Windows notification (for example, a new approval request). */
  notify: (request: NotifyRequest) => Promise<void>
}
