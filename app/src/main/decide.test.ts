/** The main process keeps everything but the text and the validated approval ID out of a notification. */
import { describe, expect, it, vi } from 'vitest'

vi.mock('electron', () => ({
  BrowserWindow: class {
    static fromWebContents(): null {
      return null
    }
  },
  Notification: { isSupported: () => true },
  dialog: {}
}))

import { parseNotification } from './decide'

describe('parseNotification', () => {
  it('keeps a valid approval ID with the text', () => {
    expect(parseNotification({ title: 'Approval needed', body: 'Post the agenda', approvalId: 'd'.repeat(32) })).toEqual({
      title: 'Approval needed',
      body: 'Post the agenda',
      approvalId: 'd'.repeat(32)
    })
  })

  it('accepts a plain notification without an approval ID', () => {
    expect(parseNotification({ title: 'Run finished', body: 'All steps done.' })).toEqual({
      title: 'Run finished',
      body: 'All steps done.'
    })
  })

  it('refuses malformed approval IDs (uppercase, short, long, non-hex, wrong type)', () => {
    const bad = ['D'.repeat(32), 'd'.repeat(31), 'd'.repeat(33), 'g'.repeat(32), 42, {}, null]
    for (const approvalId of bad) {
      expect(parseNotification({ title: 'T', body: 'B', approvalId })).toBeNull()
    }
  })

  it('refuses requests without text or structure', () => {
    expect(parseNotification({ title: 'Only a title' })).toBeNull()
    expect(parseNotification({ body: 'Only a body' })).toBeNull()
    expect(parseNotification({ title: 7, body: 'B' })).toBeNull()
    expect(parseNotification('notification')).toBeNull()
    expect(parseNotification(null)).toBeNull()
  })
})
