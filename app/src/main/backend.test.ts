/** The backend launch command differs by platform: Windows uses .exe names and Scripts\, Linux uses bin/. */
import { join } from 'node:path'
import { describe, expect, it, vi } from 'vitest'

vi.mock('electron', () => ({ app: { isPackaged: false, getAppPath: () => '' } }))

import { backendCommand } from './backend'

const base = { resourcesPath: join('opt', 'agentos', 'resources'), appPath: join('src', 'agentos', 'app') }

describe('backendCommand', () => {
  it('uses the virtualenv Python from Scripts on Windows in development', () => {
    const command = backendCommand({ ...base, platform: 'win32', isPackaged: false })
    expect(command.command).toBe(join('src', 'agentos', 'backend', '.venv', 'Scripts', 'python.exe'))
    expect(command.args).toEqual(['-m', 'agentos'])
  })

  it('uses the virtualenv Python from bin on Linux in development', () => {
    const command = backendCommand({ ...base, platform: 'linux', isPackaged: false })
    expect(command.command).toBe(join('src', 'agentos', 'backend', '.venv', 'bin', 'python'))
    expect(command.cwd).toBe(join('src', 'agentos', 'backend'))
  })

  it('starts the packaged executable, with .exe only on Windows', () => {
    expect(backendCommand({ ...base, platform: 'win32', isPackaged: true }).command).toBe(
      join('opt', 'agentos', 'resources', 'backend', 'agentos-backend.exe')
    )
    const linux = backendCommand({ ...base, platform: 'linux', isPackaged: true })
    expect(linux.command).toBe(join('opt', 'agentos', 'resources', 'backend', 'agentos-backend'))
    expect(linux.args).toEqual([])
  })
})
