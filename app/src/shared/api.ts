/** Response envelope shared by the backend, the main process and the renderer. */
export interface ApiError {
  class: string
  message: string
}

export interface ApiResult<T> {
  ok: boolean
  data?: T
  error?: ApiError
}

export interface HealthData {
  status: string
  version: string
}

/** The only API the renderer can reach (exposed by the preload script as window.agentos). */
export interface AgentOsBridge {
  health: () => Promise<ApiResult<HealthData>>
}
