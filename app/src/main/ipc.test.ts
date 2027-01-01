/** The renderer reaches the conversation-thread routes, and only in their exact shapes. */
import { describe, expect, it, vi } from 'vitest'

vi.mock('electron', () => ({
  BrowserWindow: class {
    static fromWebContents(): null {
      return null
    }
  },
  Notification: { isSupported: () => true },
  dialog: {},
  ipcMain: { handle: () => undefined },
  app: {}
}))

import { isAllowed } from './ipc'

const ID = 'a'.repeat(32)

describe('thread routes in the allowlist', () => {
  it.each([
    ['GET', '/api/threads'],
    ['GET', '/api/threads?limit=20'],
    ['POST', '/api/threads'],
    ['GET', `/api/threads/${ID}`],
    ['GET', `/api/threads/${ID}?limit=50`],
    ['POST', `/api/threads/${ID}/turns`],
    ['DELETE', `/api/threads/${ID}`]
  ])('allows %s %s', (method, path) => {
    expect(isAllowed(method, path)).toBe(true)
  })

  it.each([
    ['GET', '/api/threads/../settings'],
    ['GET', `/api/threads/${ID.toUpperCase()}`],
    ['PUT', `/api/threads/${ID}`],
    ['DELETE', '/api/threads'],
    ['POST', `/api/threads/${ID}/turns/${ID}`],
    ['GET', '/api/threads?limit=20&q=x']
  ])('refuses %s %s', (method, path) => {
    expect(isAllowed(method, path)).toBe(false)
  })
})

describe('the ordered model list in the allowlist', () => {
  it('allows saving the list', () => {
    expect(isAllowed('POST', '/api/settings/llm/models')).toBe(true)
  })

  it.each([
    ['GET', '/api/settings/llm/models'],
    ['POST', '/api/settings/llm/models/1'],
    ['POST', '/api/settings/llm/models?x=1']
  ])('refuses %s %s', (method, path) => {
    expect(isAllowed(method, path)).toBe(false)
  })
})
