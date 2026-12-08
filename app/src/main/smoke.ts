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

/** Screens visited after the profile exists, with text each must show when it loads from the real backend. */
const SCREENS: ReadonlyArray<readonly [route: string, expected: string]> = [
  ['workspace', 'No runs yet'],
  ['orchestration', 'No runs yet'],
  ['approvals', 'No actions are waiting'],
  ['integrations', 'slack.post_message'],
  ['settings', 'Risk policy'],
  ['memory', 'Remember something'],
  ['audit', 'Verify chain'],
  ['dashboard', 'approvals waiting for you'],
  ['command', 'Describe the outcome you want']
]

function screenshotPath(route: string): string {
  return SMOKE_SCREENSHOT.replace(/\.png$/i, `-${route}.png`)
}

async function capture(window: BrowserWindow, path: string): Promise<void> {
  window.moveTop()
  window.focus()
  window.webContents.invalidate()
  await sleep(SETTLE_MS)
  writeFileSync(path, (await window.webContents.capturePage()).toPNG())
  process.stdout.write(`SMOKE SCREENSHOT: ${path}\n`)
}

/** The renderer must not be able to decide approvals through the generic channel, and agentos:decide must reject
 * malformed requests before anything reaches the backend. */
async function checkApprovalBoundary(window: BrowserWindow): Promise<string | null> {
  const generic = await window.webContents.executeJavaScript(
    `window.agentos.api({ method: 'POST', path: '/api/approvals/${'a'.repeat(32)}/decision', body: {} })` +
      '.then((r) => r.error ? r.error.class : "allowed")'
  )
  if (generic !== 'forbidden') return `generic API channel answered "${generic}" to an approval decision`
  const malformed = await window.webContents.executeJavaScript(
    `window.agentos.decide({ decision: 'approve' }).then((r) => r.error ? r.error.class : "allowed")`
  )
  if (malformed !== 'validation') return `agentos:decide answered "${malformed}" to a malformed request`
  return null
}

async function visitScreens(window: BrowserWindow): Promise<string | null> {
  for (const [route, expected] of SCREENS) {
    await window.webContents.executeJavaScript(`window.location.hash = ${JSON.stringify(route)}`)
    const shown = await waitForText(window, expected)
    if (shown === null) return `#${route} never showed "${expected}" (${await pageText(window)})`
    if (route === 'settings') {
      const ready = await waitUntil(window, text => text.includes('Connected apps') && text.includes('GitHub'))
      const cards = await window.webContents.executeJavaScript(
        "['google','slack','discord','github'].every(name => document.getElementById('connector-'+name)?.closest('article')?.querySelector('button'))"
      )
      if (!ready || !cards) return 'Settings is missing its app connection controls'
    }
    process.stdout.write(`SMOKE PASS: #${route} shows "${expected}"\n`)
    if (SMOKE_SCREENSHOT && route !== 'command') await capture(window, screenshotPath(route))
  }
  return null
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
      const boundary = await checkApprovalBoundary(window)
      if (boundary) return fail(boundary)
      process.stdout.write('SMOKE PASS: approval decisions are refused on the generic channel and validated on agentos:decide\n')
      const screens = await visitScreens(window)
      if (screens) return fail(screens)
    }
    if (SMOKE_SCREENSHOT) {
      await waitUntil(window, (text) => !text.includes('Checking'))
      await capture(window, SMOKE_SCREENSHOT)
    }
    exit(0)
  } catch (error: unknown) {
    fail(error instanceof Error ? error.message : String(error))
  }
}
