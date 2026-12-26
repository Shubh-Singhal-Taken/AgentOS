/**
 * Starts the local Python backend, owns its per-launch session token, and proxies requests to it.
 * The token stays in the main process; the renderer only reaches the backend through IPC.
 */
import { type ChildProcess, spawn } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { createServer } from 'node:net'
import { join } from 'node:path'
import { app } from 'electron'
import type { ApiResult, HttpMethod } from '../shared/api'

const HOST = '127.0.0.1'
const TOKEN_HEADER = 'x-agentos-token'
const STARTUP_TIMEOUT_MS = 20_000
const POLL_INTERVAL_MS = 250
const REQUEST_TIMEOUT_MS = 30_000
const STDERR_TAIL_CHARS = 2_000

export type ExtraHeaders = Record<string, string>

export interface BackendHandle {
  request: <T>(method: HttpMethod, path: string, body?: unknown, headers?: ExtraHeaders) => Promise<ApiResult<T>>
  stop: () => void
}

export interface LaunchCommand {
  command: string
  args: string[]
  cwd: string
}

export interface LaunchContext {
  platform: NodeJS.Platform
  isPackaged: boolean
  resourcesPath: string
  appPath: string
}

/** The packaged backend executable, or the dev virtualenv's Python. Windows names differ from Linux and macOS. */
export function backendCommand({ platform, isPackaged, resourcesPath, appPath }: LaunchContext): LaunchCommand {
  const isWindows = platform === 'win32'
  if (isPackaged) {
    const dir = join(resourcesPath, 'backend')
    return { command: join(dir, isWindows ? 'agentos-backend.exe' : 'agentos-backend'), args: [], cwd: dir }
  }
  const dir = join(appPath, '..', 'backend')
  const python = isWindows ? join(dir, '.venv', 'Scripts', 'python.exe') : join(dir, '.venv', 'bin', 'python')
  return { command: python, args: ['-m', 'agentos'], cwd: dir }
}

function launchCommand(): LaunchCommand {
  return backendCommand({
    platform: process.platform,
    isPackaged: app.isPackaged,
    resourcesPath: process.resourcesPath,
    appPath: app.getAppPath()
  })
}

function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const server = createServer()
    server.once('error', reject)
    server.listen(0, HOST, () => {
      const address = server.address()
      const port = typeof address === 'object' && address ? address.port : 0
      server.close(() => (port ? resolve(port) : reject(new Error('Could not reserve a local port'))))
    })
  })
}

function errorResult<T>(errorClass: string, message: string): ApiResult<T> {
  return { ok: false, error: { class: errorClass, message } }
}

function describe(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

async function callBackend<T>(
  baseUrl: string,
  token: string,
  method: HttpMethod,
  path: string,
  body?: unknown,
  headers: ExtraHeaders = {}
): Promise<ApiResult<T>> {
  try {
    const response = await fetch(`${baseUrl}${path}`, {
      method,
      headers: {
        ...headers,
        [TOKEN_HEADER]: token,
        ...(body === undefined ? {} : { 'content-type': 'application/json' })
      },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS)
    })
    return (await response.json()) as ApiResult<T>
  } catch (error: unknown) {
    return errorResult<T>('unavailable', `AgentOS backend did not respond: ${describe(error)}`)
  }
}

async function waitUntilHealthy(baseUrl: string, token: string, child: ChildProcess, stderr: () => string): Promise<void> {
  const deadline = Date.now() + STARTUP_TIMEOUT_MS
  while (Date.now() < deadline) {
    if (child.exitCode !== null) {
      throw new Error(`Backend exited with code ${child.exitCode}. ${stderr()}`.trim())
    }
    const result = await callBackend<unknown>(baseUrl, token, 'GET', '/health')
    if (result.ok) return
    await new Promise((resolve) => setTimeout(resolve, POLL_INTERVAL_MS))
  }
  throw new Error(`Backend did not become healthy within ${STARTUP_TIMEOUT_MS / 1000} s. ${stderr()}`.trim())
}

export async function startBackend(extraEnv: Record<string, string> = {}): Promise<BackendHandle> {
  const token = randomBytes(32).toString('hex')
  const port = await freePort()
  const baseUrl = `http://${HOST}:${port}`
  const { command, args, cwd } = launchCommand()

  const child = spawn(command, args, {
    cwd,
    windowsHide: true,
    env: { ...process.env, ...extraEnv, AGENTOS_TOKEN: token, AGENTOS_PORT: String(port), PYTHONUNBUFFERED: '1' }
  })
  let stderrTail = ''
  child.stderr?.on('data', (chunk: Buffer) => {
    stderrTail = (stderrTail + chunk.toString()).slice(-STDERR_TAIL_CHARS)
  })
  child.stdout?.resume() // the backend logs to stderr; drain stdout so it never blocks
  const spawnFailed = new Promise<never>((_, reject) => child.once('error', reject))

  try {
    await Promise.race([waitUntilHealthy(baseUrl, token, child, () => stderrTail), spawnFailed])
  } catch (error: unknown) {
    child.kill()
    throw new Error(`Could not start the AgentOS backend (${command}): ${describe(error)}`)
  }

  return {
    request: <T>(method: HttpMethod, path: string, body?: unknown, headers?: ExtraHeaders) =>
      callBackend<T>(baseUrl, token, method, path, body, headers),
    stop: () => {
      if (child.exitCode === null) child.kill()
    }
  }
}
