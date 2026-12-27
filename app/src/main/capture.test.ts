/** Overlay context capture: what is read on each platform, how it is cut, and that failures never block the overlay. */
import { describe, expect, it, vi } from 'vitest'

vi.mock('electron', () => ({ clipboard: { readText: vi.fn(async () => '') } }))

import { type CaptureSources, MAX_CHIP_CHARS, captureContext, parseActiveWindow } from './capture'

function sources(overrides: Partial<CaptureSources> = {}): CaptureSources & { calls: string[][] } {
  const calls: string[][] = []
  return {
    platform: 'linux',
    env: { HYPRLAND_INSTANCE_SIGNATURE: 'test' },
    readText: async (type) => (type === 'selection' ? 'Q3 budget draft' : 'https://example.com/report'),
    isConcealed: async () => false,
    run: async (file, args) => {
      calls.push([file, ...args])
      return JSON.stringify({ title: 'Inbox - Mail', class: 'thunderbird' })
    },
    calls,
    ...overrides
  }
}

describe('captureContext', () => {
  it('reads the active window, the selection and the clipboard under Hyprland', async () => {
    const linux = sources()

    const chips = await captureContext(linux)

    expect(chips).toEqual([
      { kind: 'window', text: 'Inbox - Mail (thunderbird)' },
      { kind: 'selection', text: 'Q3 budget draft' },
      { kind: 'clipboard', text: 'https://example.com/report' }
    ])
    expect(linux.calls).toEqual([['hyprctl', 'activewindow', '-j']]) // an argument list, never a shell string
  })

  it('reads only the clipboard on Windows', async () => {
    const windows = sources({ platform: 'win32', env: {} })

    expect(await captureContext(windows)).toEqual([{ kind: 'clipboard', text: 'https://example.com/report' }])
    expect(windows.calls).toEqual([])
  })

  it('skips the window outside Hyprland and when hyprctl fails', async () => {
    const noHyprland = sources({ env: {} })
    const failing = sources({ run: () => Promise.reject(new Error('timed out')) })

    expect((await captureContext(noHyprland)).map((c) => c.kind)).toEqual(['selection', 'clipboard'])
    expect((await captureContext(failing)).map((c) => c.kind)).toEqual(['selection', 'clipboard'])
  })

  it('leaves out empty text, a clipboard equal to the selection, and anything that throws', async () => {
    const same = sources({ env: {}, readText: async () => '  same text  ' })
    const empty = sources({ env: {}, readText: async () => '   ' })
    const throwing = sources({
      env: {},
      readText: () => Promise.reject(new Error('no clipboard'))
    })

    expect(await captureContext(same)).toEqual([{ kind: 'selection', text: 'same text' }])
    expect(await captureContext(empty)).toEqual([])
    expect(await captureContext(throwing)).toEqual([])
  })

  it('leaves out a clipboard a password manager marked, or one that cannot be checked', async () => {
    const marked = sources({ platform: 'win32', env: {}, isConcealed: async () => true })
    const unsure = sources({ platform: 'win32', env: {}, isConcealed: () => Promise.reject(new Error('busy')) })

    expect(await captureContext(marked)).toEqual([])
    expect(await captureContext(unsure)).toEqual([])
  })

  it('does not wait for a clipboard owner that never answers', async () => {
    const hung = sources({ platform: 'win32', env: {}, readText: () => new Promise<string>(() => undefined) })

    const started = Date.now()
    expect(await captureContext(hung)).toEqual([])
    expect(Date.now() - started).toBeLessThan(2_000)
  })

  it('cuts long text to the backend limit', async () => {
    const long = sources({ platform: 'win32', env: {}, readText: async () => 'x'.repeat(MAX_CHIP_CHARS + 50) })

    const [chip] = await captureContext(long)

    expect(chip.text).toHaveLength(MAX_CHIP_CHARS)
  })
})

describe('parseActiveWindow', () => {
  it('uses the title and the app, or whichever exists', () => {
    expect(parseActiveWindow('{"title":"Report.pdf","class":"evince"}')).toBe('Report.pdf (evince)')
    expect(parseActiveWindow('{"title":"","class":"kitty"}')).toBe('kitty')
  })

  it('returns null for no focused window or unusable output', () => {
    expect(parseActiveWindow('{}')).toBeNull()
    expect(parseActiveWindow('Invalid')).toBeNull()
    expect(parseActiveWindow('null')).toBeNull()
  })
})
