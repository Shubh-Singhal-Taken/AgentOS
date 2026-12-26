/** Overlay placement, the --overlay flag, and the native-dialog guard that keeps the overlay open during approvals. */
import { describe, expect, it, vi } from 'vitest'

vi.mock('electron', () => ({
  BrowserWindow: class {},
  globalShortcut: { register: vi.fn(() => true) },
  screen: {},
  app: { isPackaged: false },
  shell: {}
}))

import { duringModal, modalOpen } from './modal'
import { DEFAULT_OVERLAY_SHORTCUT, OVERLAY_SIZE, overlayBounds, registerOverlayShortcut, wantsOverlay } from './overlay'

describe('wantsOverlay', () => {
  it('is true only when the exact --overlay flag is present', () => {
    expect(wantsOverlay(['agentos', '--overlay'])).toBe(true)
    expect(wantsOverlay(['agentos'])).toBe(false)
    expect(wantsOverlay(['agentos', '--overlay=1', 'overlay'])).toBe(false)
  })
})

describe('overlayBounds', () => {
  const desktop = { x: 0, y: 0, width: 1920, height: 1040 }

  it('centres the overlay horizontally, a little above the middle', () => {
    const bounds = overlayBounds(desktop)
    expect(bounds.width).toBe(OVERLAY_SIZE.width)
    expect(bounds.height).toBe(OVERLAY_SIZE.height)
    expect(bounds.x).toBe((1920 - OVERLAY_SIZE.width) / 2)
    expect(bounds.y).toBeGreaterThan(0)
    expect(bounds.y).toBeLessThan((1040 - OVERLAY_SIZE.height) / 2)
  })

  it('follows a second display that starts away from the origin', () => {
    const bounds = overlayBounds({ x: 1920, y: 200, width: 1280, height: 720 })
    expect(bounds.x).toBe(1920 + (1280 - OVERLAY_SIZE.width) / 2)
    expect(bounds.y).toBeGreaterThanOrEqual(200)
    expect(bounds.y + bounds.height).toBeLessThanOrEqual(200 + 720)
  })

  it('shrinks to fit a small screen and never leaves the work area', () => {
    const small = { x: 0, y: 0, width: 640, height: 400 }
    const bounds = overlayBounds(small)
    expect(bounds.x).toBeGreaterThanOrEqual(0)
    expect(bounds.x + bounds.width).toBeLessThanOrEqual(640)
    expect(bounds.y + bounds.height).toBeLessThanOrEqual(400)
    expect(bounds.width).toBeLessThan(OVERLAY_SIZE.width)
  })
})

describe('registerOverlayShortcut', () => {
  it('uses a three-key default that avoids common system shortcuts', () => {
    expect(DEFAULT_OVERLAY_SHORTCUT).toBe('CommandOrControl+Shift+Space')
  })

  it('reports a shortcut that throws as unavailable instead of crashing', async () => {
    const { globalShortcut } = await import('electron')
    vi.mocked(globalShortcut.register).mockImplementationOnce(() => {
      throw new Error('taken')
    })
    expect(registerOverlayShortcut('Ctrl+Shift+Space', () => undefined)).toBe(false)
  })
})

describe('duringModal', () => {
  it('marks a dialog open only while it is showing, even when it fails', async () => {
    expect(modalOpen()).toBe(false)
    let seenInside = false
    await duringModal(async () => {
      seenInside = modalOpen()
    })
    expect(seenInside).toBe(true)
    expect(modalOpen()).toBe(false)
    await expect(duringModal(() => Promise.reject(new Error('closed')))).rejects.toThrow('closed')
    expect(modalOpen()).toBe(false)
  })
})
