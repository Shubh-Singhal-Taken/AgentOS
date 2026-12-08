/** Typed calls to the AgentOS backend through the preload bridge. The main process adds the session token. */
import type {
  ApiRequest,
  ApiResult,
  Approval,
  ApprovalStatus,
  AuditEvent,
  ChainCheck,
  Connector,
  DecisionRequest,
  FileScopeMode,
  HealthData,
  HttpMethod,
  LlmStatus,
  MemoryItem,
  MemoryType,
  Profile,
  Recommendation,
  RiskTier,
  Role,
  Run,
  RunRating,
  RunStatus,
  SettingsChange,
  SettingsData,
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
  retryStep: (profileId: string, runId: string, key: string) =>
    call<Run>('POST', `/api/runs/${runId}/steps/${key}/retry`, undefined, profileId),
  cancelRun: (profileId: string, runId: string) => call<Run>('POST', `/api/runs/${runId}/cancel`, undefined, profileId),
  listApprovals: (profileId: string, status?: ApprovalStatus) =>
    call<Approval[]>('GET', status ? `/api/approvals?status=${status}` : '/api/approvals', undefined, profileId),
  connectors: (profileId: string) => call<Connector[]>('GET', '/api/connectors', undefined, profileId),
  setGoogleClient: (profileId: string, path: string) =>
    call<Connector[]>('POST', '/api/connectors/google/client', { path }, profileId),
  connectGoogle: (profileId: string) => call<Connector[]>('POST', '/api/connectors/google/connect', undefined, profileId),
  disconnectGoogle: (profileId: string) =>
    call<{ note: string | null; connectors: Connector[] }>('POST', '/api/connectors/google/disconnect', undefined, profileId),
  connectSlack: (profileId: string, token: string) =>
    call<{ bot: string; team: string; private_channels: boolean; connectors: Connector[] }>(
      'POST',
      '/api/connectors/slack/token',
      { token },
      profileId
    ),
  disconnectSlack: (profileId: string) =>
    call<{ note: string | null; connectors: Connector[] }>('POST', '/api/connectors/slack/disconnect', undefined, profileId),
  connectGitHub: (profileId: string) =>
    call<{ user_code: string; verification_uri: string; connectors: Connector[] }>(
      'POST',
      '/api/connectors/github/connect',
      undefined,
      profileId
    ),
  disconnectGitHub: (profileId: string) =>
    call<{ note: string | null; connectors: Connector[] }>('POST', '/api/connectors/github/disconnect', undefined, profileId),
  connectDiscord: (profileId: string, token: string) =>
    call<{ bot: string; connectors: Connector[] }>('POST', '/api/connectors/discord/token', { token }, profileId),
  disconnectDiscord: (profileId: string) =>
    call<{ note: string | null; connectors: Connector[] }>('POST', '/api/connectors/discord/disconnect', undefined, profileId),
  tools: () => call<ToolInfo[]>('GET', '/api/tools'),
  audit: (profileId: string, runId?: string, limit = 200) =>
    call<AuditEvent[]>(
      'GET',
      runId ? `/api/audit?run_id=${runId}&limit=${limit}` : `/api/audit?limit=${limit}`,
      undefined,
      profileId
    ),
  verifyAudit: (profileId: string) => call<ChainCheck>('POST', '/api/audit/verify', undefined, profileId),
  runRating: (profileId: string, runId: string) =>
    call<RunRating | null>('GET', `/api/runs/${runId}/feedback`, undefined, profileId),
  rateRun: (profileId: string, runId: string, rating: RunRating['rating'], note: string) =>
    call<RunRating>('POST', `/api/runs/${runId}/feedback`, { rating, note }, profileId),
  recommendations: (profileId: string) => call<Recommendation[]>('GET', '/api/recommendations', undefined, profileId),
  memory: (profileId: string, type: MemoryType | null, query: string) => {
    const params = new URLSearchParams()
    if (type) params.set('type', type)
    if (query.trim()) params.set('q', query.trim())
    const search = params.toString()
    return call<{ items: MemoryItem[]; types: MemoryType[]; search_mode: 'keyword' | 'hybrid' | null }>(
      'GET',
      search ? `/api/memory?${search}` : '/api/memory',
      undefined,
      profileId
    )
  },
  addMemory: (profileId: string, type: MemoryType, content: string) =>
    call<MemoryItem>('POST', '/api/memory', { type, content }, profileId),
  editMemory: (profileId: string, itemId: string, type: MemoryType, content: string) =>
    call<MemoryItem>('POST', `/api/memory/${itemId}`, { type, content }, profileId),
  deleteMemory: (profileId: string, itemId: string) =>
    call<{ deleted: string }>('DELETE', `/api/memory/${itemId}`, undefined, profileId),
  settings: (profileId: string) => call<SettingsData>('GET', '/api/settings', undefined, profileId),
  saveLlm: (profileId: string, body: { provider: string; model: string; base_url: string; models_folder?: string }) =>
    call<SettingsChange>('POST', '/api/settings/llm', body, profileId),
  resetLlm: (profileId: string) => call<SettingsChange>('POST', '/api/settings/llm/reset', undefined, profileId),
  saveKey: (profileId: string, name: string, value: string) =>
    call<SettingsChange>('POST', `/api/settings/keys/${name}`, { value }, profileId),
  removeKey: (profileId: string, name: string) =>
    call<SettingsChange>('DELETE', `/api/settings/keys/${name}`, undefined, profileId),
  saveFileScope: (profileId: string, mode: FileScopeMode, folders: string[]) =>
    call<SettingsChange>('POST', '/api/settings/file-scope', { mode, folders }, profileId),
  savePolicy: (profileId: string, overrides: Record<string, RiskTier>, approvalExpiryMinutes: number) =>
    call<SettingsChange>(
      'POST',
      '/api/settings/policy',
      { overrides, approval_expiry_minutes: approvalExpiryMinutes },
      profileId
    ),
  setRole: (profileId: string, targetId: string, role: Role) =>
    call<Profile[]>('POST', `/api/profiles/${targetId}/role`, { role }, profileId),
  decide: (request: DecisionRequest): Promise<ApiResult<Approval>> => window.agentos.decide(request),
  /** With an approval ID, clicking the notification opens that request in the Approval Center. */
  notify: (title: string, body: string, approvalId?: string): Promise<void> =>
    window.agentos.notify(approvalId ? { title, body, approvalId } : { title, body }),
  onOpenApproval: (listener: (approvalId: string) => void): (() => void) => window.agentos.onOpenApproval(listener)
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
