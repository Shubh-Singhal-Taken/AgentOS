/**
 * The hotkey overlay: a small always-on-top window that floats over whatever app is in front, like a command bar.
 *
 * Windows and macOS: a global shortcut toggles it. Linux/Wayland compositors don't let apps grab global keys, so the
 * compositor binds the key to `agentos --overlay`; the single-instance lock delivers that to the running app.
 * Esc or clicking elsewhere hides it, except while a native approval dialog is open (see modal.ts).
 */
import { BrowserWindow, globalShortcut, screen, type Rectangle, type WebContents } from 'electron'
import type { ContextChip, OverlayContext } from '../shared/api'
import { modalOpen } from './modal'
import { loadRenderer, lockNavigation, secureWebPreferences } from './windows'

export const OVERLAY_FLAG = '--overlay'
export const DEFAULT_OVERLAY_SHORTCUT = 'CommandOrControl+Shift+Space'
export const OVERLAY_SIZE = { width: 720, height: 480 }
const TOP_FRACTION = 0.18
const EDGE_MARGIN = 16
const BLUR_GRACE_MS = 120

export interface OverlayController {
  show(): void
  hide(): void
  toggle(): void
  isVisible(): boolean
  /** True when `contents` belongs to the overlay window (used to accept overlay-only IPC). */
  owns(contents: WebContents): boolean
  /** What was captured when the overlay was last summoned. The ID changes with every summons. */
  context(): Promise<OverlayContext>
  destroy(): void
}

/** Reads context when the overlay is summoned; must never reject. */
export type Capture = () => Promise<ContextChip[]>

export function wantsOverlay(argv: readonly string[]): boolean {
  return argv.includes(OVERLAY_FLAG)
}

/** Horizontally centred, a little above the middle, and always inside the display's work area. */
export function overlayBounds(workArea: Rectangle, size: { width: number; height: number } = OVERLAY_SIZE): Rectangle {
  const width = Math.max(0, Math.min(size.width, workArea.width - 2 * EDGE_MARGIN))
  const height = Math.max(0, Math.min(size.height, workArea.height - 2 * EDGE_MARGIN))
  const x = workArea.x + Math.round((workArea.width - width) / 2)
  const preferredY = workArea.y + Math.round(workArea.height * TOP_FRACTION)
  const y = Math.min(preferredY, workArea.y + workArea.height - height - EDGE_MARGIN)
  return { x, y: Math.max(workArea.y, y), width, height }
}

function buildWindow(): BrowserWindow {
  const window = new BrowserWindow({
    ...OVERLAY_SIZE,
    show: false,
    frame: false,
    transparent: true,
    backgroundColor: '#00000000',
    alwaysOnTop: true,
    skipTaskbar: true,
    resizable: false,
    minimizable: false,
    maximizable: false,
    fullscreenable: false,
    title: 'AgentOS',
    webPreferences: secureWebPreferences()
  })
  window.setAlwaysOnTop(true, 'floating')
  lockNavigation(window)
  window.webContents.on('before-input-event', (event, input) => {
    if (input.type === 'keyDown' && input.key === 'Escape') {
      event.preventDefault()
      window.hide()
    }
  })
  window.on('blur', () => {
    setTimeout(() => {
      if (!window.isDestroyed() && !window.isFocused() && !modalOpen()) window.hide()
    }, BLUR_GRACE_MS)
  })
  loadRenderer(window, 'overlay')
  return window
}

export function createOverlay(capture: Capture = () => Promise.resolve([])): OverlayController {
  let window: BrowserWindow | null = null
  let ready = false
  let summons = 0 // the latest show request; 0 when it was cancelled or completed
  let captured = 0 // the latest summons whose capture has finished
  let latest: { id: number; chips: Promise<ContextChip[]> } = { id: 0, chips: Promise.resolve([]) }

  const present = (target: BrowserWindow): void => {
    const display = screen.getDisplayNearestPoint(screen.getCursorScreenPoint())
    target.setBounds(overlayBounds(display.workArea))
    target.show()
    target.focus()
  }

  // Shown only once the window has painted and this summons' context is read, so the active window captured is the
  // app the person was in, not the overlay itself.
  const reveal = (target: BrowserWindow): void => {
    if (summons === 0 || !ready || captured !== summons || target.isDestroyed()) return
    summons = 0
    present(target)
  }

  const ensure = (): BrowserWindow => {
    if (window && !window.isDestroyed()) return window
    const created = buildWindow()
    ready = false
    created.once('ready-to-show', () => {
      ready = true
      reveal(created)
    })
    // What was captured is only for that summons. However the overlay is hidden (Esc, clicking away, Run, the
    // hotkey), it is dropped; the ID stays, so a reloaded overlay page cannot bring removed chips back.
    created.on('hide', () => {
      latest = { id: latest.id, chips: Promise.resolve([]) }
    })
    created.on('closed', () => {
      window = null
    })
    window = created
    return created
  }

  const controller: OverlayController = {
    show: () => {
      if (controller.isVisible()) return
      const target = ensure()
      const id = latest.id + 1
      summons = id
      const chips = capture().catch(() => [] as ContextChip[])
      latest = { id, chips }
      void chips.then(() => {
        captured = Math.max(captured, id) // an older capture finishing late never hides a newer one
        reveal(target)
      })
    },
    hide: () => {
      summons = 0
      if (window && !window.isDestroyed()) window.hide()
    },
    // A second press before the window is shown cancels the first; the hotkey never hides the overlay while a
    // native approval dialog is open, because that would pull the dialog's parent away mid-decision.
    toggle: () => {
      if (modalOpen()) return
      if (controller.isVisible() || summons !== 0) controller.hide()
      else controller.show()
    },
    isVisible: () => Boolean(window && !window.isDestroyed() && window.isVisible()),
    owns: (contents) => Boolean(window && !window.isDestroyed() && window.webContents.id === contents.id),
    context: async () => {
      const { id, chips } = latest
      return { id, chips: await chips }
    },
    destroy: () => {
      if (window && !window.isDestroyed()) window.destroy()
      window = null
    }
  }
  return controller
}

/** Returns false when another app already owns the shortcut; the caller reports that instead of failing silently. */
export function registerOverlayShortcut(accelerator: string, onPress: () => void): boolean {
  try {
    return globalShortcut.register(accelerator, onPress)
  } catch {
    return false
  }
}
