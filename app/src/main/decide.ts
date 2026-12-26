/**
 * Approval decisions, handled in the main process rather than through the renderer's generic API channel.
 *
 * Approving first re-reads the request from the backend (never trusting text sent by the page), checks that it is
 * still pending with the same payload hash, and shows a native confirmation dialog with the exact action. Only after
 * the person clicks "Approve and run" is the decision sent, with the payload hash in the confirmation header. The
 * renderer cannot set that header, and the decision route is not on its allowlist.
 */
import { BrowserWindow, Notification, dialog, type MessageBoxOptions, type WebContents } from 'electron'
import type { Approval, ApiResult, Decision, DecisionRequest, NotifyRequest } from '../shared/api'
import type { BackendHandle } from './backend'
import { duringModal } from './modal'

const PROFILE_HEADER = 'x-agentos-profile'
const CONFIRM_HEADER = 'x-agentos-confirmed'
const HEX_ID = /^[0-9a-f]{32}$/
const HASH = /^[0-9a-f]{64}$/
const DECISIONS: ReadonlySet<Decision> = new Set(['approve', 'reject', 'edit'])
const MAX_REASON = 500
const MAX_ARGS_BYTES = 64 * 1024
const MAX_VALUE_CHARS = 600
const MAX_TITLE = 120
const MAX_BODY = 300
const APPROVE_BUTTON = 1

function refused<T>(errorClass: string, message: string): ApiResult<T> {
  return { ok: false, error: { class: errorClass, message } }
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function parseDecision(raw: unknown): DecisionRequest | null {
  if (!isPlainObject(raw)) return null
  const { profileId, approvalId, decision, payloadHash, reason, args } = raw
  if (typeof profileId !== 'string' || !HEX_ID.test(profileId)) return null
  if (typeof approvalId !== 'string' || !HEX_ID.test(approvalId)) return null
  if (typeof decision !== 'string' || !DECISIONS.has(decision as Decision)) return null
  if (typeof payloadHash !== 'string' || !HASH.test(payloadHash)) return null
  if (reason !== undefined && (typeof reason !== 'string' || reason.length > MAX_REASON)) return null
  if (args !== undefined && (!isPlainObject(args) || JSON.stringify(args).length > MAX_ARGS_BYTES)) return null
  return { profileId, approvalId, decision: decision as Decision, payloadHash, reason, args }
}

/** One escaped line per value: text written by the AI model (or copied from an email or web page) cannot add lines
 * that look like other fields of this dialog. */
function showValue(value: unknown): string {
  const text = JSON.stringify(value) ?? 'null'
  return text.length > MAX_VALUE_CHARS ? `${text.slice(0, MAX_VALUE_CHARS)}… (${text.length} characters in total)` : text
}

function describe(approval: Approval): string {
  const { payload } = approval
  const lines = [`App: ${payload.app}`, `Action: ${payload.tool}`, '', 'Exactly what will be sent:']
  for (const [key, value] of Object.entries(payload.args)) lines.push(`  ${key} = ${showValue(value)}`)
  lines.push(
    '',
    `Step description (written by the AI planner): ${showValue(payload.title)}`,
    `Payload hash: ${approval.payload_hash.slice(0, 16)}…`,
    'It runs as soon as you approve it.'
  )
  return lines.join('\n')
}

async function confirmWithPerson(sender: WebContents, approval: Approval): Promise<boolean> {
  const options: MessageBoxOptions = {
    type: 'warning',
    title: 'Approve action · AgentOS',
    message: `Approve ${approval.payload.tool} in ${approval.payload.app}?`,
    detail: describe(approval),
    buttons: ['Cancel', 'Approve and run'],
    defaultId: 0,
    cancelId: 0,
    noLink: true
  }
  const window = BrowserWindow.fromWebContents(sender)
  const { response } = await duringModal(() =>
    window ? dialog.showMessageBox(window, options) : dialog.showMessageBox(options)
  )
  return response === APPROVE_BUTTON
}

export async function decide(backend: BackendHandle, sender: WebContents, raw: unknown): Promise<ApiResult<Approval>> {
  const request = parseDecision(raw)
  if (!request) return refused('validation', 'Invalid decision.')
  const headers = { [PROFILE_HEADER]: request.profileId }
  const path = `/api/approvals/${request.approvalId}/decision`
  const body = { decision: request.decision, payload_hash: request.payloadHash, reason: request.reason, args: request.args }
  if (request.decision !== 'approve') return backend.request<Approval>('POST', path, body, headers)

  const current = await backend.request<Approval>('GET', `/api/approvals/${request.approvalId}`, undefined, headers)
  if (!current.ok || !current.data) return current
  if (current.data.status !== 'pending' || current.data.payload_hash !== request.payloadHash) {
    return refused('conflict', 'This action changed or was already decided. Review it again.')
  }
  if (!(await confirmWithPerson(sender, current.data))) {
    return refused('cancelled', 'Not approved. Nothing was run.')
  }
  return backend.request<Approval>('POST', path, body, { ...headers, [CONFIRM_HEADER]: request.payloadHash })
}

/** The main process tells the page about a clicked approval notification on this channel, carrying only the approval
 * ID that the notification was created with. */
const OPEN_APPROVAL_CHANNEL = 'agentos:open-approval'

/** The page chooses the title and body. An approval notification also names its approval, and nothing else is kept
 * from the request, so no route, URL or script from the page can travel with a click. */
export function parseNotification(raw: unknown): NotifyRequest | null {
  if (!isPlainObject(raw)) return null
  const { title, body, approvalId } = raw
  if (typeof title !== 'string' || typeof body !== 'string') return null
  if (approvalId === undefined) return { title, body }
  if (typeof approvalId !== 'string' || !HEX_ID.test(approvalId)) return null
  return { title, body, approvalId }
}

/** A Windows notification, shown only while the AgentOS window is not in focus. Clicking it brings the window back and,
 * for an approval notification, opens that request in the Approval Center (through the page's own route for it). */
export function notify(sender: WebContents, raw: unknown): void {
  const request = parseNotification(raw)
  if (!request || !Notification.isSupported()) return
  const window = BrowserWindow.fromWebContents(sender)
  if (window?.isFocused()) return
  const notification = new Notification({ title: request.title.slice(0, MAX_TITLE), body: request.body.slice(0, MAX_BODY) })
  notification.on('click', () => {
    if (!window) return
    if (window.isMinimized()) window.restore()
    window.show()
    window.focus()
    if (request.approvalId && !sender.isDestroyed()) sender.send(OPEN_APPROVAL_CHANNEL, request.approvalId)
  })
  notification.show()
}
