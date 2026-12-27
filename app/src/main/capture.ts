/**
 * Context capture for the hotkey overlay. It runs only when the person summons the overlay, never in the background.
 * The overlay shows every item as a chip the person can remove before sending; the backend keeps only a short,
 * secret-scanned excerpt of what is sent.
 *
 * - Linux with Hyprland: the active window's title and app (hyprctl, read before the overlay takes focus) and the
 *   primary selection (the text highlighted with the mouse; no keystrokes are simulated).
 * - Every platform: the clipboard.
 */
import { execFile } from 'node:child_process'
import { clipboard } from 'electron'
import type { ContextChip } from '../shared/api'

/** Same limit as the backend's MAX_CAPTURE_CHARS: longer text is cut, not refused. */
export const MAX_CHIP_CHARS = 8_000
export const HYPRCTL_TIMEOUT_MS = 500
/** A clipboard owner that does not answer must not keep the overlay from opening. */
export const CLIPBOARD_TIMEOUT_MS = 500
const HYPRCTL_MAX_OUTPUT = 64 * 1024
/** Markers password managers put on what they copy, so clipboard watchers leave it alone. Best effort: a manager that
 * sets neither is not detected, which is why every chip is shown and can be removed before sending. */
const CONCEALED_FORMATS = [
  'electron application/osclipboard;format="ExcludeClipboardContentFromMonitorProcessing"', // Windows
  'x-kde-passwordManagerHint' // KDE and KeePassXC on Linux
]

export interface CaptureSources {
  platform: NodeJS.Platform
  env: Readonly<Record<string, string | undefined>>
  readText(type: 'clipboard' | 'selection'): Promise<string>
  /** True when a password manager marked the clipboard as not to be read by other apps. */
  isConcealed(): Promise<boolean>
  /** Runs a program with an argument list (never a shell) and resolves with its standard output. */
  run(file: string, args: readonly string[], timeoutMs: number): Promise<string>
}

function clip(text: string): string {
  return text.trim().slice(0, MAX_CHIP_CHARS)
}

/** "Title (app)" from `hyprctl activewindow -j`, or null when there is no focused window or the output is unusable. */
export function parseActiveWindow(output: string): string | null {
  let value: unknown
  try {
    value = JSON.parse(output)
  } catch {
    return null
  }
  if (!value || typeof value !== 'object') return null
  const record = value as Record<string, unknown>
  const title = typeof record.title === 'string' ? record.title.trim() : ''
  const app = typeof record.class === 'string' ? record.class.trim() : ''
  if (title && app) return `${title} (${app})`
  return title || app || null
}

async function activeWindow(sources: CaptureSources): Promise<string | null> {
  if (sources.platform !== 'linux' || !sources.env.HYPRLAND_INSTANCE_SIGNATURE) return null
  try {
    return parseActiveWindow(await sources.run('hyprctl', ['activewindow', '-j'], HYPRCTL_TIMEOUT_MS))
  } catch {
    return null // hyprctl missing, slow or failing: the overlay opens without a window chip
  }
}

function withTimeout<T>(work: Promise<T>, ms: number, fallback: T): Promise<T> {
  return new Promise((resolve) => {
    const timer = setTimeout(() => resolve(fallback), ms)
    work.then(
      (value) => {
        clearTimeout(timer)
        resolve(value)
      },
      () => {
        clearTimeout(timer)
        resolve(fallback)
      }
    )
  })
}

async function read(sources: CaptureSources, type: 'clipboard' | 'selection'): Promise<string> {
  try {
    return clip(await withTimeout(sources.readText(type), CLIPBOARD_TIMEOUT_MS, ''))
  } catch {
    return ''
  }
}

async function concealed(sources: CaptureSources): Promise<boolean> {
  try {
    return await withTimeout(sources.isConcealed(), CLIPBOARD_TIMEOUT_MS, true) // unsure: leave the clipboard out
  } catch {
    return true
  }
}

/** Never rejects: anything that cannot be read is left out. */
export async function captureContext(sources: CaptureSources): Promise<ContextChip[]> {
  const chips: ContextChip[] = []
  const window = await activeWindow(sources)
  if (window) chips.push({ kind: 'window', text: clip(window) })
  const selection = sources.platform === 'linux' ? await read(sources, 'selection') : ''
  if (selection) chips.push({ kind: 'selection', text: selection })
  const copied = (await concealed(sources)) ? '' : await read(sources, 'clipboard')
  if (copied && copied !== selection) chips.push({ kind: 'clipboard', text: copied })
  return chips
}

export function electronSources(): CaptureSources {
  return {
    platform: process.platform,
    env: process.env,
    // Electron 45's clipboard is asynchronous; on Linux `clipboard.selection` is the primary selection.
    readText: async (type) => {
      if (type === 'clipboard') return clipboard.readText()
      return clipboard.selection ? clipboard.selection.readText() : ''
    },
    isConcealed: async () => {
      for (const format of CONCEALED_FORMATS) {
        if (await clipboard.has(format)) return true
      }
      return false
    },
    run: (file, args, timeoutMs) =>
      new Promise<string>((resolve, reject) => {
        const options = { timeout: timeoutMs, maxBuffer: HYPRCTL_MAX_OUTPUT, windowsHide: true }
        execFile(file, [...args], options, (error: Error | null, stdout: string | Buffer) => {
          if (error) reject(error)
          else resolve(String(stdout))
        })
      })
  }
}
