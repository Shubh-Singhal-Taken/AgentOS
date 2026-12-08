/** Preload: the renderer's only door to the main process. Exposes a small, typed API as window.agentos. */
import { contextBridge, ipcRenderer, type IpcRendererEvent } from 'electron'
import type { AgentOsBridge } from '../shared/api'

const OPEN_APPROVAL = 'agentos:open-approval'
const APPROVAL_ID = /^[0-9a-f]{32}$/

/** The main process sends only an approval ID on this channel (see decide.ts). Anything else is dropped here, so the
 * page can never be told to open an arbitrary route. */
function onOpenApproval(listener: (approvalId: string) => void): () => void {
  const handler = (_event: IpcRendererEvent, approvalId: unknown): void => {
    if (typeof approvalId === 'string' && APPROVAL_ID.test(approvalId)) listener(approvalId)
  }
  ipcRenderer.on(OPEN_APPROVAL, handler)
  return () => ipcRenderer.removeListener(OPEN_APPROVAL, handler)
}

const bridge: AgentOsBridge = {
  health: () => ipcRenderer.invoke('agentos:health'),
  api: (request) => ipcRenderer.invoke('agentos:api', request),
  decide: (request) => ipcRenderer.invoke('agentos:decide', request),
  notify: (request) => ipcRenderer.invoke('agentos:notify', request),
  onOpenApproval
}

contextBridge.exposeInMainWorld('agentos', bridge)
