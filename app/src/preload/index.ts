/** Preload: the renderer's only door to the main process. Exposes a small, typed API as window.agentos. */
import { contextBridge, ipcRenderer } from 'electron'
import type { AgentOsBridge } from '../shared/api'

const bridge: AgentOsBridge = {
  health: () => ipcRenderer.invoke('agentos:health')
}

contextBridge.exposeInMainWorld('agentos', bridge)
