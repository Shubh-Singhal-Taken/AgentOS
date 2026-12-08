/** Notification and deep-link wiring in the ready app: the approval ID travels with the notification request, and a
 * notification click lands on that request in the Approval Center. */
import { render, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import type { ApiRequest } from '../../shared/api'
import { ReadyApp } from './App'
import { admin, approval, APPROVAL_ID, llm } from './test/fixtures'

const apiMock = vi.mocked(window.agentos.api) as unknown as Mock
const onOpenApprovalMock = window.agentos.onOpenApproval as unknown as Mock

beforeEach(() => {
  window.location.hash = ''
  apiMock.mockImplementation(async () => ({ ok: false, error: { class: 'unavailable', message: 'No answer was stubbed.' } }))
})

function renderReady() {
  return render(
    <ReadyApp
      version="0.1.0"
      llm={llm}
      profile={admin}
      profiles={[admin]}
      onSwitchProfile={() => undefined}
      onReload={() => undefined}
    />
  )
}

describe('approval notifications', () => {
  it('sends the approval ID with the notification request', async () => {
    window.location.hash = '#approvals'
    apiMock.mockImplementation(async (request: ApiRequest) => {
      if (request.method === 'GET' && request.path === '/api/approvals?status=pending') return { ok: true, data: [approval] }
      if (request.method === 'GET' && request.path === '/api/approvals') return { ok: true, data: [] }
      return { ok: false, error: { class: 'unavailable', message: `unexpected ${request.path}` } }
    })
    renderReady()
    await waitFor(() => expect(window.agentos.notify).toHaveBeenCalled())
    expect(window.agentos.notify).toHaveBeenCalledWith({
      title: 'Approval needed · AgentOS',
      body: expect.stringContaining('Post the agenda in Slack'),
      approvalId: APPROVAL_ID
    })
  })

  it('opens the approval route when a notification click arrives', async () => {
    let openApproval: ((id: string) => void) | undefined
    onOpenApprovalMock.mockImplementation((listener: (id: string) => void) => {
      openApproval = listener
      return () => undefined
    })
    window.location.hash = '#dashboard'
    renderReady()
    expect(openApproval).toBeTypeOf('function')
    openApproval?.(APPROVAL_ID)
    await waitFor(() => expect(window.location.hash).toBe(`#approvals/${APPROVAL_ID}`))
  })
})
