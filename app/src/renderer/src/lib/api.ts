/** Typed calls to the AgentOS backend through the preload bridge. The main process adds the session token. */
import type {
  ApiRequest,
  ApiResult,
  Approval,
  ApprovalStatus,
  Connector,
  DecisionRequest,
  HealthData,
  HttpMethod,
  LlmStatus,
  Profile,
  Role,
  Run,
  RunStatus,
  ToolInfo
} from '../../../shared/api'

const ACTIVE_PROFILE_KEY = 'agentos.activeProfile'

function call<T>(method: HttpMethod, path: string, body?: unknown, profileId?: string): Promise<ApiResult<T>> {
  const request: ApiRequest = { method, path, body, profileId }
  return window.agentos.api<T>(request)
}

export const api = {
  health: (): Promise<ApiResult<HealthData>> => window.agentos.health(),
  listProfiles: () => call<Profile[]>('GET', '/api/profiles'),
  createProfile: (displayName: string, role: Role, actingProfileId?: string) =>
    call<Profile>('POST', '/api/profiles', { display_name: displayName, role }, actingProfileId),
  llmStatus: () => call<LlmStatus>('GET', '/api/llm'),
  submitGoal: (profileId: string, goalText: string) => call<Run>('POST', '/api/runs', { goal_text: goalText }, profileId),
  answerClarification: (profileId: string, runId: string, answer: string) =>
    call<Run>('POST', `/api/runs/${runId}/clarifications`, { answer }, profileId),
  listRuns: (profileId: string, limit = 20) => call<Run[]>('GET', `/api/runs?limit=${limit}`, undefined, profileId),
  getRun: (profileId: string, runId: string) => call<Run>('GET', `/api/runs/${runId}`, undefined, profileId),
  startRun: (profileId: string, runId: string) => call<Run>('POST', `/api/runs/${runId}/start`, undefined, profileId),
  cancelRun: (profileId: string, runId: string) => call<Run>('POST', `/api/runs/${runId}/cancel`, undefined, profileId),
  listApprovals: (profileId: string, status?: ApprovalStatus) =>
    call<Approval[]>('GET', status ? `/api/approvals?status=${status}` : '/api/approvals', undefined, profileId),
  connectors: (profileId: string) => call<Connector[]>('GET', '/api/connectors', undefined, profileId),
  setGoogleClient: (profileId: string, path: string) =>
    call<Connector[]>('POST', '/api/connectors/google/client', { path }, profileId),
  connectGoogle: (profileId: string) => call<Connector[]>('POST', '/api/connectors/google/connect', undefined, profileId),
  disconnectGoogle: (profileId: string) =>
    call<{ note: string | null; connectors: Connector[] }>('POST', '/api/connectors/google/disconnect', undefined, profileId),
  connectDiscord: (profileId: string, token: string) =>
    call<{ bot: string; connectors: Connector[] }>('POST', '/api/connectors/discord/token', { token }, profileId),
  disconnectDiscord: (profileId: string) =>
    call<{ note: string | null; connectors: Connector[] }>('POST', '/api/connectors/discord/disconnect', undefined, profileId),
  tools: () => call<ToolInfo[]>('GET', '/api/tools'),
  decide: (request: DecisionRequest): Promise<ApiResult<Approval>> => window.agentos.decide(request),
  notify: (title: string, body: string): Promise<void> => window.agentos.notify({ title, body })
}

export const TERMINAL_STATUSES: ReadonlySet<RunStatus> = new Set([
  'SUCCEEDED',
  'PARTIALLY_SUCCEEDED',
  'FAILED',
  'CANCELLED'
])

export function isActive(run: Run): boolean {
  return ['RUNNING', 'WAITING_FOR_APPROVAL', 'RETRYING'].includes(run.status)
}

export function errorMessage(result: ApiResult<unknown>, fallback: string): string {
  return result.error?.message ?? fallback
}

export function describeError(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

export function loadActiveProfileId(): string | null {
  try {
    return window.localStorage.getItem(ACTIVE_PROFILE_KEY)
  } catch {
    return null // storage unavailable: fall back to the first profile
  }
}

export function saveActiveProfileId(profileId: string): void {
  try {
    window.localStorage.setItem(ACTIVE_PROFILE_KEY, profileId)
  } catch {
    // storage unavailable: the choice simply is not remembered across restarts
  }
}
