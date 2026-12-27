/** Preload: the renderer's only door to the main process. Exposes a small, typed API as window.agentos. */
import { contextBridge, ipcRenderer, type IpcRendererEvent } from 'electron'
import type { AgentOsBridge, ContextChip, OverlayContext } from '../shared/api'

const OPEN_APPROVAL = 'agentos:open-approval'
const OPEN_RUN = 'agentos:open-run'
const APPROVAL_ID = /^[0-9a-f]{32}$/ // approval and run IDs share this format
const OVERLAY_CONTEXT = 'agentos:overlay-context'
const CHIP_KINDS = new Set(['window', 'selection', 'clipboard', 'file'])
const MAX_CHIP_CHARS = 8_000
const MAX_CHIPS = 4

/** Keeps only well-formed chips from the main process, so the page never receives anything else on this channel. */
async function overlayContext(): Promise<OverlayContext> {
  const raw: unknown = await ipcRenderer.invoke(OVERLAY_CONTEXT)
  const value = raw && typeof raw === 'object' ? (raw as { id?: unknown; chips?: unknown }) : {}
  const id = typeof value.id === 'number' && Number.isSafeInteger(value.id) ? value.id : 0
  const chips = (Array.isArray(value.chips) ? value.chips : [])
    .filter(
      (chip): chip is ContextChip =>
        Boolean(chip) &&
        typeof chip === 'object' &&
        CHIP_KINDS.has((chip as ContextChip).kind) &&
        typeof (chip as ContextChip).text === 'string' &&
        (chip as ContextChip).text.length <= MAX_CHIP_CHARS
    )
    .slice(0, MAX_CHIPS)
    .map((chip) => ({ kind: chip.kind, text: chip.text }))
  return { id, chips }
}

/** The main process sends only an approval ID on this channel (see decide.ts). Anything else is dropped here, so the
 * page can never be told to open an arbitrary route. */
function onOpenApproval(listener: (approvalId: string) => void): () => void {
  const handler = (_event: IpcRendererEvent, approvalId: unknown): void => {
    if (typeof approvalId === 'string' && APPROVAL_ID.test(approvalId)) listener(approvalId)
  }
  ipcRenderer.on(OPEN_APPROVAL, handler)
  return () => ipcRenderer.removeListener(OPEN_APPROVAL, handler)
}

/** Same rule as approvals: only a run ID passes; the main process validates it again before acting. */
function onOpenRun(listener: (runId: string) => void): () => void {
  const handler = (_event: IpcRendererEvent, runId: unknown): void => {
    if (typeof runId === 'string' && APPROVAL_ID.test(runId)) listener(runId)
  }
  ipcRenderer.on(OPEN_RUN, handler)
  return () => ipcRenderer.removeListener(OPEN_RUN, handler)
}

const bridge: AgentOsBridge = {
  health: () => ipcRenderer.invoke('agentos:health'),
  api: (request) => ipcRenderer.invoke('agentos:api', request),
  decide: (request) => ipcRenderer.invoke('agentos:decide', request),
  notify: (request) => ipcRenderer.invoke('agentos:notify', request),
  onOpenApproval,
  openRun: (runId) => ipcRenderer.invoke(OPEN_RUN, runId),
  onOpenRun,
  overlayContext
}

contextBridge.exposeInMainWorld('agentos', bridge)
