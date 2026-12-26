/** Shared window hardening and renderer loading for every AgentOS window (main window and overlay). */
import { join } from 'node:path'
import { app, shell, type BrowserWindow, type WebPreferences } from 'electron'

export type RendererView = 'overlay'

export function secureWebPreferences(extra: Partial<WebPreferences> = {}): WebPreferences {
  return {
    preload: join(__dirname, '../preload/index.js'),
    contextIsolation: true,
    sandbox: true,
    nodeIntegration: false,
    ...extra
  }
}

/** Pages never navigate away or open windows; https links go to the system browser. */
export function lockNavigation(window: BrowserWindow): void {
  window.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('https://')) void shell.openExternal(url)
    return { action: 'deny' }
  })
  window.webContents.on('will-navigate', (event) => event.preventDefault())
}

export function loadRenderer(window: BrowserWindow, view?: RendererView): void {
  const devServerUrl = process.env['ELECTRON_RENDERER_URL']
  if (!app.isPackaged && devServerUrl) {
    void window.loadURL(view ? `${devServerUrl}#${view}` : devServerUrl)
  } else {
    void window.loadFile(join(__dirname, '../renderer/index.html'), view ? { hash: view } : undefined)
  }
}
