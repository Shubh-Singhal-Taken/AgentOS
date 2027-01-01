/**
 * IPC surface for the renderer. The renderer may only call the routes listed here; the main process adds the
 * session token and the acting profile header, so neither secret handling nor arbitrary URLs reach the page.
 */
import { ipcMain, type IpcMainInvokeEvent } from 'electron'
import type { ApiRequest, ApiResult, HealthData, HttpMethod } from '../shared/api'
import type { BackendHandle } from './backend'
import { decide, notify } from './decide'

const PROFILE_HEADER = 'x-agentos-profile'
const HEX_ID = '[0-9a-f]{32}'
const PROFILE_ID = new RegExp(`^${HEX_ID}$`)
const MAX_PATH_LENGTH = 300
const MAX_BODY_BYTES = 64 * 1024
const APPROVAL_QUERY = `(status=(pending|approved|rejected|expired|invalidated)|run_id=${HEX_ID}|limit=\\d{1,3})`
// Audit filters are bounded here and validated again by the backend, which binds every value as a parameter.
const AUDIT_QUERY =
  `(run_id=${HEX_ID}|limit=\\d{1,3}|event_type=[a-z_.]{1,60}|actor=[a-z_:%0-9A-F]{1,120}` +
  `|outcome=[A-Za-z_]{1,30}|q=[\\w%.!~*'()-]{1,300})`

const ROUTES: ReadonlyArray<readonly [HttpMethod, RegExp]> = [
  ['GET', /^\/api\/profiles$/],
  ['POST', /^\/api\/profiles$/],
  ['GET', /^\/api\/tools$/],
  ['GET', /^\/api\/llm$/],
  ['GET', /^\/api\/runs(\?limit=\d{1,3})?$/],
  ['POST', /^\/api\/runs$/],
  ['GET', new RegExp(`^/api/runs/${HEX_ID}$`)],
  ['POST', new RegExp(`^/api/runs/${HEX_ID}/clarifications$`)],
  ['GET', new RegExp(`^/api/audit(\\?${AUDIT_QUERY}(&${AUDIT_QUERY})*)?$`)],
  ['POST', /^\/api\/audit\/verify$/],
  ['POST', new RegExp(`^/api/runs/${HEX_ID}/(start|cancel)$`)],
  ['POST', new RegExp(`^/api/runs/${HEX_ID}/steps/S[0-9]{1,2}/retry$`)],
  ['GET', new RegExp(`^/api/approvals(\\?${APPROVAL_QUERY}(&${APPROVAL_QUERY})*)?$`)],
  ['GET', new RegExp(`^/api/approvals/${HEX_ID}$`)],
  ['GET', /^\/api\/connectors$/],
  ['POST', /^\/api\/connectors\/google\/(client|connect|disconnect)$/],
  ['POST', /^\/api\/connectors\/slack\/(token|disconnect)$/],
  ['POST', /^\/api\/connectors\/github\/(connect|disconnect)$/],
  ['GET', new RegExp(`^/api/runs/${HEX_ID}/feedback$`)],
  ['POST', new RegExp(`^/api/runs/${HEX_ID}/feedback$`)],
  ['GET', /^\/api\/recommendations$/],
  ['GET', /^\/api\/memory(\?[\w%.+&=*-]{1,700})?$/],
  ['POST', /^\/api\/memory$/],
  ['POST', new RegExp(`^/api/memory/${HEX_ID}$`)],
  ['DELETE', new RegExp(`^/api/memory/${HEX_ID}$`)],
  ['GET', /^\/api\/settings$/],
  ['POST', /^\/api\/settings\/(llm|llm\/reset|llm\/fallbacks|llm\/models|file-scope|policy|resources)$/],
  ['POST', /^\/api\/settings\/keys\/[A-Z][A-Z0-9_]{2,40}$/],
  ['DELETE', /^\/api\/settings\/keys\/[A-Z][A-Z0-9_]{2,40}$/],
  ['POST', new RegExp(`^/api/profiles/${HEX_ID}/role$`)],
  ['POST', /^\/api\/connectors\/discord\/(token|disconnect)$/],
  // W05-W07: run deletion and memory provenance, request-again (never approves), memory lifecycle, team, policy
  // history and profile deletion. Each route enforces ownership and role checks in the backend.
  ['DELETE', new RegExp(`^/api/runs/${HEX_ID}$`)],
  ['GET', new RegExp(`^/api/runs/${HEX_ID}/memory$`)],
  ['POST', new RegExp(`^/api/approvals/${HEX_ID}/request-again$`)],
  ['POST', new RegExp(`^/api/recommendations/${HEX_ID}/(dismiss|snooze)$`)],
  ['POST', new RegExp(`^/api/memory/${HEX_ID}/(confirm|dismiss)$`)],
  ['GET', new RegExp(`^/api/memory/${HEX_ID}/(history|usage)$`)],
  ['POST', new RegExp(`^/api/memory/${HEX_ID}/restore/${HEX_ID}$`)],
  ['GET', /^\/api\/team$/],
  ['POST', /^\/api\/team$/],
  ['POST', new RegExp(`^/api/team/${HEX_ID}$`)],
  ['DELETE', new RegExp(`^/api/team/${HEX_ID}$`)],
  ['GET', /^\/api\/settings\/policy\/history$/],
  ['POST', /^\/api\/settings\/policy\/restore\/[1-9][0-9]{0,6}$/],
  ['DELETE', new RegExp(`^/api/profiles/${HEX_ID}$`)],
  // Contextual memory: conversation threads. The backend scopes every thread to the acting profile (others get 404)
  // and keeps Auditors read-only. Goals inside a thread still go through POST /api/runs.
  ['GET', /^\/api\/threads(\?limit=\d{1,3})?$/],
  ['POST', /^\/api\/threads$/],
  ['GET', new RegExp(`^/api/threads/${HEX_ID}(\\?limit=\\d{1,3})?$`)],
  ['POST', new RegExp(`^/api/threads/${HEX_ID}/turns$`)],
  ['DELETE', new RegExp(`^/api/threads/${HEX_ID}$`)],
  // Habit loop: the person's own week (verified work only), their time estimates, and their morning brief.
  ['GET', /^\/api\/stats\/week$/],
  ['GET', /^\/api\/stats\/estimates$/],
  ['PUT', /^\/api\/stats\/estimates$/],
  ['GET', /^\/api\/brief$/],
  ['PUT', /^\/api\/brief$/],
  ['POST', /^\/api\/brief\/run$/]
  // Approval decisions are deliberately absent: they go through agentos:decide (native confirmation, see decide.ts).
]

type BackendGetter = () => BackendHandle | null

function refused<T>(errorClass: string, message: string): ApiResult<T> {
  return { ok: false, error: { class: errorClass, message } }
}

export function isAllowed(method: unknown, path: unknown): method is HttpMethod {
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

/** Only the app's own page may call the backend: the built files (file://) or, in development, the Vite server. */
function fromAppPage(event: IpcMainInvokeEvent): boolean {
  const url = event.senderFrame?.url ?? ''
  const devServer = process.env['ELECTRON_RENDERER_URL']
  return url.startsWith('file://') || (!!devServer && url.startsWith(devServer))
}

export function registerIpc(getBackend: BackendGetter, startError: () => string): void {
  ipcMain.handle('agentos:health', async (event): Promise<ApiResult<HealthData>> => {
    if (!fromAppPage(event)) return refused('forbidden', 'Unknown caller.')
    const backend = getBackend()
    if (!backend) return refused('unavailable', startError())
    return backend.request<HealthData>('GET', '/health')
  })

  ipcMain.handle('agentos:api', async (event, request: ApiRequest): Promise<ApiResult<unknown>> => {
    if (!fromAppPage(event)) return refused('forbidden', 'Unknown caller.')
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

  ipcMain.handle('agentos:decide', async (event, request: unknown): Promise<ApiResult<unknown>> => {
    if (!fromAppPage(event)) return refused('forbidden', 'Unknown caller.')
    const backend = getBackend()
    if (!backend) return refused('unavailable', startError())
    return decide(backend, event.sender, request)
  })

  ipcMain.handle('agentos:notify', (event, request: unknown): void => {
    if (fromAppPage(event)) notify(event.sender, request)
  })
}
