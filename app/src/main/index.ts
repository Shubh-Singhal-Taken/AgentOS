/**
 * Electron main process: single instance, a sandboxed window, the backend lifecycle, and a narrow IPC surface.
 * `--smoke` runs the full chain (window → preload → IPC → backend) headless and exits 0 on success, 1 on failure.
 */
import { join } from 'node:path'
import { BrowserWindow, app, ipcMain, shell } from 'electron'
import type { ApiResult, HealthData } from '../shared/api'
import { type BackendHandle, startBackend } from './backend'

const IS_SMOKE = process.argv.includes('--smoke')
const SMOKE_TIMEOUT_MS = 30_000
const SMOKE_POLL_MS = 250
const CONNECTED_TEXT = 'Backend connected'

let backend: BackendHandle | null = null
let backendStartError = 'The backend has not started yet.'

function createWindow(): BrowserWindow {
  const window = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1024,
    minHeight: 700,
    show: false,
    title: 'AgentOS',
    autoHideMenuBar: true,
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false
    }
  })
  window.once('ready-to-show', () => {
    if (!IS_SMOKE) window.show()
  })
  window.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('https://')) void shell.openExternal(url)
    return { action: 'deny' }
  })
  window.webContents.on('will-navigate', (event) => event.preventDefault())

  const devServerUrl = process.env['ELECTRON_RENDERER_URL']
  if (!app.isPackaged && devServerUrl) void window.loadURL(devServerUrl)
  else void window.loadFile(join(__dirname, '../renderer/index.html'))
  return window
}

function registerIpc(): void {
  ipcMain.handle('agentos:health', async (): Promise<ApiResult<HealthData>> => {
    if (!backend) return { ok: false, error: { class: 'unavailable', message: backendStartError } }
    return backend.request<HealthData>('GET', '/health')
  })
}

async function runSmoke(window: BrowserWindow): Promise<void> {
  const deadline = Date.now() + SMOKE_TIMEOUT_MS
  let pageText = ''
  while (Date.now() < deadline) {
    try {
      pageText = String(await window.webContents.executeJavaScript('document.body ? document.body.innerText : ""'))
    } catch {
      pageText = ''
    }
    if (pageText.includes(CONNECTED_TEXT)) {
      process.stdout.write(`SMOKE PASS: renderer shows "${CONNECTED_TEXT}" (${pageText.replace(/\s+/g, ' ').trim()})\n`)
      exitApp(0)
      return
    }
    await new Promise((resolve) => setTimeout(resolve, SMOKE_POLL_MS))
  }
  process.stdout.write(`SMOKE FAIL: page text was "${pageText.replace(/\s+/g, ' ').trim()}"; backend: ${backendStartError}\n`)
  exitApp(1)
}

/** app.exit() skips quit events, so the backend is stopped explicitly first. */
function exitApp(code: number): void {
  backend?.stop()
  app.exit(code)
}

if (!app.requestSingleInstanceLock()) {
  app.quit()
} else {
  app.on('second-instance', () => {
    const [window] = BrowserWindow.getAllWindows()
    if (window) {
      if (window.isMinimized()) window.restore()
      window.focus()
    }
  })

  app.whenReady().then(async () => {
    registerIpc()
    try {
      backend = await startBackend()
      backendStartError = ''
    } catch (error: unknown) {
      backendStartError = error instanceof Error ? error.message : String(error)
      process.stderr.write(`${backendStartError}\n`)
    }
    const window = createWindow()
    if (IS_SMOKE) window.webContents.once('did-finish-load', () => void runSmoke(window))
  })

  app.on('window-all-closed', () => app.quit())
  app.on('will-quit', () => backend?.stop())
  process.on('exit', () => backend?.stop())
}
