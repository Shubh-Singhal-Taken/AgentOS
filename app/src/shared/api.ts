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
  status: string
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
}

export interface LlmStatus {
  provider: string
  label: string
  model: string
  configured: boolean
  key_name: string | null
  is_cloud: boolean
  privacy_note: string | null
}

/** The only API the renderer can reach (exposed by the preload script as window.agentos). */
export interface AgentOsBridge {
  health: () => Promise<ApiResult<HealthData>>
  api: <T>(request: ApiRequest) => Promise<ApiResult<T>>
}
