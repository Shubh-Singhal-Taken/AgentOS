/**
 * Electron main process: single instance, a sandboxed main window, the hotkey overlay, the backend lifecycle, and a
 * narrow IPC surface. Closing the main window quits the app (the hidden overlay never keeps it running).
 * `--smoke` runs the full chain (window → preload → IPC → backend) headless and exits 0 on success, 1 on failure.
 */
import { rmSync } from 'node:fs'
import { join } from 'node:path'
import { BrowserWindow, app, globalShortcut, ipcMain } from 'electron'
import { type BackendHandle, startBackend } from './backend'
import { registerIpc } from './ipc'
import { createLauncher, launchTarget } from './launch'
import { captureContext, electronSources } from './capture'
import { DEFAULT_OVERLAY_SHORTCUT, type OverlayController, createOverlay, registerOverlayShortcut } from './overlay'
import { SMOKE_SCREENSHOT, runSmoke } from './smoke'
import { loadRenderer, lockNavigation, secureWebPreferences } from './windows'

const IS_SMOKE = process.argv.includes('--smoke')
const STARTED_FOR_OVERLAY = launchTarget(process.argv) === 'overlay'
const OPEN_RUN = 'agentos:open-run'
const OVERLAY_CONTEXT = 'agentos:overlay-context'
const RUN_ID = /^[0-9a-f]{32}$/

let backend: BackendHandle | null = null
let backendStartError = 'The backend has not started yet.'
let mainWindow: BrowserWindow | null = null
let overlay: OverlayController | null = null
const launcher = createLauncher()

function createWindow(showWhenReady: boolean): BrowserWindow {
  const window = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1024,
    minHeight: 700,
    show: false,
    title: 'AgentOS',
    autoHideMenuBar: true,
    // screenshots must repaint even when the window is behind others
    webPreferences: secureWebPreferences({ backgroundThrottling: !SMOKE_SCREENSHOT })
  })
  window.once('ready-to-show', () => {
    if (showWhenReady) window.show()
  })
  window.on('closed', () => {
    mainWindow = null
    if (!IS_SMOKE) app.quit()
  })
  lockNavigation(window)
  loadRenderer(window)
  return window
}

/** Brings the main window forward, creating it again if it was closed. */
function showMain(): BrowserWindow {
  if (!mainWindow || mainWindow.isDestroyed()) {
    mainWindow = createWindow(true)
    return mainWindow
  }
  if (!mainWindow.isVisible()) mainWindow.show()
  if (mainWindow.isMinimized()) mainWindow.restore()
  mainWindow.focus()
  return mainWindow
}

/** The overlay asks for a run to be opened in the main window; only the overlay may ask, and only with a run ID. */
function registerOverlayIpc(): void {
  ipcMain.handle(OPEN_RUN, (event, runId: unknown): void => {
    if (!overlay?.owns(event.sender) || typeof runId !== 'string' || !RUN_ID.test(runId)) return
    overlay.hide()
    const window = showMain()
    const send = (): void => window.webContents.send(OPEN_RUN, runId)
    if (window.webContents.isLoading()) window.webContents.once('did-finish-load', send)
    else send()
  })
  // What was captured when the overlay was summoned. Only the overlay may read it; anything else gets nothing.
  ipcMain.handle(OVERLAY_CONTEXT, (event) =>
    overlay?.owns(event.sender) ? overlay.context() : Promise.resolve({ id: 0, chips: [] })
  )
}

/** The overlay is never part of a smoke run; a taken shortcut is reported, not fatal (Linux binds it in Hyprland). */
function startOverlay(): void {
  if (IS_SMOKE) return
  const sources = electronSources()
  overlay = createOverlay(() => captureContext(sources))
  registerOverlayIpc()
  if (!registerOverlayShortcut(DEFAULT_OVERLAY_SHORTCUT, () => overlay?.toggle())) {
    process.stderr.write(`AgentOS overlay: ${DEFAULT_OVERLAY_SHORTCUT} is unavailable; use "agentos --overlay".\n`)
  }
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
  app.on('second-instance', (_event, argv) => launcher.request(launchTarget(argv)))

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
    // A smoke run shows the window only for a screenshot; a launch for the overlay keeps the main window hidden.
    mainWindow = createWindow(IS_SMOKE ? Boolean(SMOKE_SCREENSHOT) : !STARTED_FOR_OVERLAY)
    startOverlay()
    if (STARTED_FOR_OVERLAY) launcher.request('overlay')
    launcher.ready({ showMain: () => void showMain(), toggleOverlay: () => overlay?.toggle() })
    if (IS_SMOKE) {
      const window = mainWindow
      window.webContents.once('did-finish-load', () => void runSmoke(window, exitApp, () => backendStartError))
    }
  })

  app.on('window-all-closed', () => app.quit())
  app.on('will-quit', () => {
    globalShortcut.unregisterAll()
    overlay?.destroy()
    backend?.stop()
  })
  process.on('exit', () => backend?.stop())
}
