/** Typed calls to the AgentOS backend through the preload bridge. The main process adds the session token. */
import type {
  ApiRequest,
  ApiResult,
  Approval,
  ApprovalStatus,
  AuditEvent,
  BackupModel,
  BriefState,
  AuditFilters,
  ChainCheck,
  Connector,
  ContextChip,
  DecisionRequest,
  FileScopeMode,
  HealthData,
  HttpMethod,
  LlmStatus,
  MemoryItem,
  MemoryType,
  MemoryUsage,
  MemoryVersion,
  NewTurn,
  OverlayContext,
  PolicyVersion,
  Profile,
  Recommendation,
  RiskTier,
  Role,
  Run,
  RunMemoryUse,
  RunRating,
  RunStatus,
  SettingsChange,
  SettingsData,
  TeamMember,
  TeamMemberInput,
  Thread,
  ThreadDetail,
  ThreadRun,
  ThreadSurface,
  ToolInfo,
  Turn,
  WeekStats
} from '../../../shared/api'

const ACTIVE_PROFILE_KEY = 'agentos.activeProfile'

function call<T>(method: HttpMethod, path: string, body?: unknown, profileId?: string): Promise<ApiResult<T>> {
  const request: ApiRequest = { method, path, body, profileId }
  return window.agentos.api<T>(request)
}

/** The query string for audit filters. Empty filters are left out; the backend bounds every value again. */
export function auditQuery(filters: AuditFilters): string {
  const params = new URLSearchParams()
  if (filters.runId) params.set('run_id', filters.runId)
  if (filters.eventType?.trim()) params.set('event_type', filters.eventType.trim())
  if (filters.actor?.trim()) params.set('actor', filters.actor.trim())
  if (filters.outcome?.trim()) params.set('outcome', filters.outcome.trim())
  if (filters.text?.trim()) params.set('q', filters.text.trim().slice(0, 100))
  params.set('limit', String(filters.limit ?? 200))
  return params.toString().replace(/\+/g, '%20')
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
  /** Audit events filtered by the backend (bounded and parameterised), so the app never loads the whole log. */
  auditFiltered: (profileId: string, filters: AuditFilters) =>
    call<AuditEvent[]>('GET', `/api/audit?${auditQuery(filters)}`, undefined, profileId),
  deleteRun: (profileId: string, runId: string) =>
    call<{ run_id: string; removed: Record<string, number> }>('DELETE', `/api/runs/${runId}`, undefined, profileId),
  runMemory: (profileId: string, runId: string) =>
    call<RunMemoryUse[]>('GET', `/api/runs/${runId}/memory`, undefined, profileId),
  /** A new request with the identical payload for an expired one. It never approves; approving still needs decide. */
  requestAgain: (profileId: string, approvalId: string) =>
    call<Approval>('POST', `/api/approvals/${approvalId}/request-again`, undefined, profileId),
  dismissRecommendation: (profileId: string, goalKey: string) =>
    call<Recommendation[]>('POST', `/api/recommendations/${goalKey}/dismiss`, undefined, profileId),
  snoozeRecommendation: (profileId: string, goalKey: string, days = 7) =>
    call<Recommendation[]>('POST', `/api/recommendations/${goalKey}/snooze`, { days }, profileId),
  confirmSuggestion: (profileId: string, itemId: string) =>
    call<MemoryItem>('POST', `/api/memory/${itemId}/confirm`, undefined, profileId),
  dismissSuggestion: (profileId: string, itemId: string) =>
    call<{ dismissed: string }>('POST', `/api/memory/${itemId}/dismiss`, undefined, profileId),
  memoryHistory: (profileId: string, itemId: string) =>
    call<{ item: MemoryItem; versions: MemoryVersion[] }>('GET', `/api/memory/${itemId}/history`, undefined, profileId),
  restoreMemory: (profileId: string, itemId: string, versionId: string) =>
    call<MemoryItem>('POST', `/api/memory/${itemId}/restore/${versionId}`, undefined, profileId),
  memoryUsage: (profileId: string, itemId: string) =>
    call<MemoryUsage[]>('GET', `/api/memory/${itemId}/usage`, undefined, profileId),
  team: (profileId: string) => call<TeamMember[]>('GET', '/api/team', undefined, profileId),
  addTeamMember: (profileId: string, member: TeamMemberInput) =>
    call<TeamMember>('POST', '/api/team', member, profileId),
  editTeamMember: (profileId: string, memberId: string, member: TeamMemberInput) =>
    call<TeamMember>('POST', `/api/team/${memberId}`, member, profileId),
  removeTeamMember: (profileId: string, memberId: string) =>
    call<{ deleted: string }>('DELETE', `/api/team/${memberId}`, undefined, profileId),
  // Contextual memory: conversation threads for the Home screen and the hotkey overlay.
  listThreads: (profileId: string, limit = 20) =>
    call<Thread[]>('GET', `/api/threads?limit=${limit}`, undefined, profileId),
  createThread: (profileId: string, surface: ThreadSurface, title?: string) =>
    call<Thread>('POST', '/api/threads', { surface, title: title ?? null }, profileId),
  getThread: (profileId: string, threadId: string) =>
    call<ThreadDetail>('GET', `/api/threads/${threadId}`, undefined, profileId),
  /** Record a turn without starting a run, typically the agent's reply once a run finishes. */
  addTurn: (profileId: string, threadId: string, turn: NewTurn) =>
    call<Turn>('POST', `/api/threads/${threadId}/turns`, turn, profileId),
  deleteThread: (profileId: string, threadId: string) =>
    call<{ deleted: string; turns: number }>('DELETE', `/api/threads/${threadId}`, undefined, profileId),
  /** Submit a goal inside a conversation: the planner gets the earlier turns and the captured chips as context. */
  submitGoalInThread: (profileId: string, threadId: string, goalText: string, context: ContextChip[] = []) =>
    call<ThreadRun>('POST', '/api/runs', { goal_text: goalText, thread_id: threadId, context }, profileId),
  policyHistory: (profileId: string) =>
    call<PolicyVersion[]>('GET', '/api/settings/policy/history', undefined, profileId),
  restorePolicy: (profileId: string, version: number) =>
    call<SettingsChange>('POST', `/api/settings/policy/restore/${version}`, undefined, profileId),
  deleteProfile: (profileId: string, targetId: string, confirmName: string) =>
    call<{ profile_id: string; profiles: Profile[] }>(
      'DELETE',
      `/api/profiles/${targetId}`,
      { confirm_name: confirmName },
      profileId
    ),
  verifyAudit: (profileId: string) => call<ChainCheck>('POST', '/api/audit/verify', undefined, profileId),
  runRating: (profileId: string, runId: string) =>
    call<RunRating | null>('GET', `/api/runs/${runId}/feedback`, undefined, profileId),
  rateRun: (profileId: string, runId: string, rating: RunRating['rating'], note: string) =>
    call<RunRating>('POST', `/api/runs/${runId}/feedback`, { rating, note }, profileId),
  recommendations: (profileId: string) => call<Recommendation[]>('GET', '/api/recommendations', undefined, profileId),
  // Habit loop: the week's verified work, per-step time estimates, and the morning brief.
  weekStats: (profileId: string) => call<WeekStats>('GET', '/api/stats/week', undefined, profileId),
  timeEstimates: (profileId: string) => call<Record<string, number>>('GET', '/api/stats/estimates', undefined, profileId),
  saveTimeEstimates: (profileId: string, minutes: Record<string, number>) =>
    call<Record<string, number>>('PUT', '/api/stats/estimates', { minutes }, profileId),
  brief: (profileId: string) => call<BriefState>('GET', '/api/brief', undefined, profileId),
  saveBrief: (profileId: string, enabled: boolean, time: string) =>
    call<BriefState>('PUT', '/api/brief', { enabled, time }, profileId),
  runBriefNow: (profileId: string) =>
    call<NonNullable<BriefState['last']>>('POST', '/api/brief/run', undefined, profileId),
  memory: (profileId: string, type: MemoryType | null, query: string) => {
    const params = new URLSearchParams()
    if (type) params.set('type', type)
    if (query.trim()) params.set('q', query.trim())
    const search = params.toString()
    return call<{ items: MemoryItem[]; types: MemoryType[]; search_mode: 'keyword' | 'hybrid' | null; suggestions?: MemoryItem[] }>(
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
  saveFallbacks: (profileId: string, models: BackupModel[]) =>
    call<SettingsChange>('POST', '/api/settings/llm/fallbacks', { models }, profileId),
  /** Every AI model in the order it is tried; `models_folder` applies when the first one is Ollama. */
  saveModels: (profileId: string, models: BackupModel[], modelsFolder?: string) =>
    call<SettingsChange>('POST', '/api/settings/llm/models', { models, models_folder: modelsFolder }, profileId),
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
  /** The overlay's captured context (window, selection, clipboard) for its latest summons. */
  overlayContext: (): Promise<OverlayContext> => window.agentos.overlayContext(),
  notify: (title: string, body: string, approvalId?: string): Promise<void> =>
    window.agentos.notify(approvalId ? { title, body, approvalId } : { title, body }),
  onOpenApproval: (listener: (approvalId: string) => void): (() => void) => window.agentos.onOpenApproval(listener),
  /** Overlay only: hide the overlay and show this run in the main window. */
  openRun: (runId: string): Promise<void> => window.agentos.openRun(runId),
  onOpenRun: (listener: (runId: string) => void): (() => void) => window.agentos.onOpenRun(listener)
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
