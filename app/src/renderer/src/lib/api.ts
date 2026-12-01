/** Typed calls to the AgentOS backend through the preload bridge. The main process adds the session token. */
import type { ApiRequest, ApiResult, HealthData, HttpMethod, LlmStatus, Profile, Role, Run } from '../../../shared/api'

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
    call<Run>('POST', `/api/runs/${runId}/clarifications`, { answer }, profileId)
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
