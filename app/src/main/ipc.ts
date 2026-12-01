/**
 * IPC surface for the renderer. The renderer may only call the routes listed here; the main process adds the
 * session token and the acting profile header, so neither secret handling nor arbitrary URLs reach the page.
 */
import { ipcMain } from 'electron'
import type { ApiRequest, ApiResult, HealthData, HttpMethod } from '../shared/api'
import type { BackendHandle } from './backend'

const PROFILE_HEADER = 'x-agentos-profile'
const HEX_ID = '[0-9a-f]{32}'
const PROFILE_ID = new RegExp(`^${HEX_ID}$`)
const MAX_PATH_LENGTH = 300
const MAX_BODY_BYTES = 64 * 1024

const ROUTES: ReadonlyArray<readonly [HttpMethod, RegExp]> = [
  ['GET', /^\/api\/profiles$/],
  ['POST', /^\/api\/profiles$/],
  ['GET', /^\/api\/tools$/],
  ['GET', /^\/api\/llm$/],
  ['GET', /^\/api\/runs(\?limit=\d{1,3})?$/],
  ['POST', /^\/api\/runs$/],
  ['GET', new RegExp(`^/api/runs/${HEX_ID}$`)],
  ['POST', new RegExp(`^/api/runs/${HEX_ID}/clarifications$`)],
  ['GET', new RegExp(`^/api/audit(\\?(run_id=${HEX_ID})?&?(limit=\\d{1,3})?)?$`)],
  ['POST', /^\/api\/audit\/verify$/]
]

type BackendGetter = () => BackendHandle | null

function refused<T>(errorClass: string, message: string): ApiResult<T> {
  return { ok: false, error: { class: errorClass, message } }
}

function isAllowed(method: unknown, path: unknown): method is HttpMethod {
  return (
    typeof method === 'string' &&
    typeof path === 'string' &&
    path.length <= MAX_PATH_LENGTH &&
    ROUTES.some(([allowedMethod, pattern]) => allowedMethod === method && pattern.test(path))
  )
}

function bodyTooLarge(body: unknown): boolean {
  if (body === undefined) return false
  try {
    return JSON.stringify(body).length > MAX_BODY_BYTES
  } catch {
    return true
  }
}

export function registerIpc(getBackend: BackendGetter, startError: () => string): void {
  ipcMain.handle('agentos:health', async (): Promise<ApiResult<HealthData>> => {
    const backend = getBackend()
    if (!backend) return refused('unavailable', startError())
    return backend.request<HealthData>('GET', '/health')
  })

  ipcMain.handle('agentos:api', async (_event, request: ApiRequest): Promise<ApiResult<unknown>> => {
    const backend = getBackend()
    if (!backend) return refused('unavailable', startError())
    if (!request || !isAllowed(request.method, request.path)) {
      return refused('forbidden', 'This request is not allowed from the app window.')
    }
    if (bodyTooLarge(request.body)) return refused('validation', 'The request is too large.')
    const headers: Record<string, string> = {}
    if (request.profileId !== undefined) {
      if (typeof request.profileId !== 'string' || !PROFILE_ID.test(request.profileId)) {
        return refused('validation', 'Invalid profile.')
      }
      headers[PROFILE_HEADER] = request.profileId
    }
    return backend.request(request.method, request.path, request.body, headers)
  })
}
