/**
 * Headless smoke check, used only with `--smoke` (never in normal use):
 *   1. wait until the window shows "Backend connected" (window -> preload -> IPC -> backend all work)
 *   2. AGENTOS_SMOKE_PROFILE=<name>: fill the first-run form, create the profile, wait for the Command Center
 *   3. AGENTOS_SMOKE_SCREENSHOT=<file.png>: save a screenshot of the final screen
 * Prints SMOKE PASS / SMOKE FAIL and exits 0 / 1.
 */
import { writeFileSync } from 'node:fs'
import type { BrowserWindow } from 'electron'

const STEP_TIMEOUT_MS = 30_000
const POLL_MS = 250
const SETTLE_MS = 600

export const SMOKE_SCREENSHOT = process.env['AGENTOS_SMOKE_SCREENSHOT'] ?? ''
const SMOKE_PROFILE = process.env['AGENTOS_SMOKE_PROFILE'] ?? ''

const sleep = (ms: number): Promise<void> => new Promise((resolve) => setTimeout(resolve, ms))

async function pageText(window: BrowserWindow): Promise<string> {
  try {
    const text = await window.webContents.executeJavaScript('document.body ? document.body.innerText : ""')
    return String(text).replace(/\s+/g, ' ').trim()
  } catch {
    return ''
  }
}

async function waitUntil(window: BrowserWindow, done: (text: string) => boolean): Promise<string | null> {
  const deadline = Date.now() + STEP_TIMEOUT_MS
  while (Date.now() < deadline) {
    const current = await pageText(window)
    if (done(current)) return current
    await sleep(POLL_MS)
  }
  return null
}

const waitForText = (window: BrowserWindow, text: string): Promise<string | null> =>
  waitUntil(window, (current) => current.includes(text))

async function createProfileThroughUi(window: BrowserWindow, name: string): Promise<void> {
  const script = `(() => {
    const input = document.getElementById('display-name');
    if (!input) return false;
    const setValue = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
    setValue.call(input, ${JSON.stringify(name)});
    input.dispatchEvent(new Event('input', { bubbles: true }));
    setTimeout(() => document.querySelector('form button[type=submit]').click(), 50);
    return true;
  })()`
  const filled = await window.webContents.executeJavaScript(script)
  if (!filled) throw new Error('The first-run form was not on screen.')
}

export async function runSmoke(window: BrowserWindow, exit: (code: number) => void, backendError: () => string): Promise<void> {
  const fail = (reason: string): void => {
    process.stdout.write(`SMOKE FAIL: ${reason}; backend: ${backendError() || 'ok'}\n`)
    exit(1)
  }
  try {
    const connected = await waitForText(window, 'Backend connected')
    if (connected === null) return fail(`page never showed "Backend connected" (${await pageText(window)})`)
    process.stdout.write(`SMOKE PASS: renderer shows "Backend connected" (${connected})\n`)

    if (SMOKE_PROFILE) {
      await createProfileThroughUi(window, SMOKE_PROFILE)
      const shell = await waitForText(window, 'Command Center')
      if (shell === null) return fail(`Command Center did not open after creating a profile (${await pageText(window)})`)
      process.stdout.write(`SMOKE PASS: profile created through the UI; shell shows (${shell.slice(0, 300)})\n`)
    }
    if (SMOKE_SCREENSHOT) {
      await waitUntil(window, (text) => !text.includes('Checking'))
      window.moveTop()
      window.focus()
      window.webContents.invalidate()
      await sleep(SETTLE_MS)
      writeFileSync(SMOKE_SCREENSHOT, (await window.webContents.capturePage()).toPNG())
      process.stdout.write(`SMOKE SCREENSHOT: ${SMOKE_SCREENSHOT}\n`)
    }
    exit(0)
  } catch (error: unknown) {
    fail(error instanceof Error ? error.message : String(error))
  }
}
