/**
 * Electron main process: single instance, a sandboxed window, the backend lifecycle, and a narrow IPC surface.
 * `--smoke` runs the full chain (window → preload → IPC → backend) headless and exits 0 on success, 1 on failure.
 */
import { rmSync } from 'node:fs'
import { join } from 'node:path'
import { BrowserWindow, app, shell } from 'electron'
import { type BackendHandle, startBackend } from './backend'
import { registerIpc } from './ipc'
import { SMOKE_SCREENSHOT, runSmoke } from './smoke'

const IS_SMOKE = process.argv.includes('--smoke')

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
      nodeIntegration: false,
      backgroundThrottling: !SMOKE_SCREENSHOT // screenshots must repaint even when the window is behind others
    }
  })
  window.once('ready-to-show', () => {
    if (!IS_SMOKE || SMOKE_SCREENSHOT) window.show() // a screenshot needs a painted, visible window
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

/** Smoke runs use a throwaway data folder, emptied first, so they never touch the user's real AgentOS data. */
function backendEnv(): Record<string, string> {
  if (!IS_SMOKE) return {}
  const smokeDir = join(app.getPath('temp'), 'agentos-smoke')
  rmSync(smokeDir, { recursive: true, force: true })
  return { AGENTOS_DATA_DIR: smokeDir }
}

/** app.exit() skips quit events, so the backend is stopped explicitly first. */
function exitApp(code: number): void {
  backend?.stop()
  app.exit(code)
}

if (IS_SMOKE && SMOKE_SCREENSHOT) {
  app.commandLine.appendSwitch('disable-features', 'CalculateNativeWinOcclusion') // keep painting when covered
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
    registerIpc(
      () => backend,
      () => backendStartError
    )
    try {
      backend = await startBackend(backendEnv())
      backendStartError = ''
    } catch (error: unknown) {
      backendStartError = error instanceof Error ? error.message : String(error)
      process.stderr.write(`${backendStartError}\n`)
    }
    const window = createWindow()
    if (IS_SMOKE) {
      window.webContents.once('did-finish-load', () => void runSmoke(window, exitApp, () => backendStartError))
    }
  })

  app.on('window-all-closed', () => app.quit())
  app.on('will-quit', () => backend?.stop())
  process.on('exit', () => backend?.stop())
}
