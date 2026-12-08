/** Approval Center deep-link behaviour (highlight, focus, honest messages when the request is gone) and the role
 * boundary on the decision controls. */
import { render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import type { ApiRequest, Approval } from '../../../shared/api'
import { admin, approval, APPROVAL_ID, auditor, member } from '../test/fixtures'
import { ApprovalCenter } from './ApprovalCenter'

const apiMock = vi.mocked(window.agentos.api) as unknown as Mock

beforeEach(() => {
  apiMock.mockImplementation(async (request: ApiRequest) => {
    if (request.method === 'GET' && request.path === '/api/approvals?status=pending') return { ok: true, data: [approval] }
    if (request.method === 'GET' && request.path === '/api/approvals') return { ok: true, data: [] }
    return { ok: false, error: { class: 'unavailable', message: `unexpected ${request.path}` } }
  })
})

describe('approval deep link', () => {
  it('highlights, focuses and scrolls to the linked approval once it has loaded', async () => {
    render(<ApprovalCenter profile={admin} onChanged={() => undefined} focus={{ id: APPROVAL_ID, token: 1 }} />)
    const linked = await screen.findByRole('article', { name: 'Post the agenda in Slack' })
    expect(linked.getAttribute('data-approval-id')).toBe(APPROVAL_ID)
    await waitFor(() => expect(linked.className).toContain('is-highlighted'))
    await waitFor(() => expect(document.activeElement).toBe(linked))
  })

  it('says so when the linked approval is no longer waiting', async () => {
    apiMock.mockImplementation(async (request: ApiRequest) => {
      if (request.method === 'GET' && request.path === '/api/approvals?status=pending') return { ok: true, data: [] }
      if (request.method === 'GET' && request.path === '/api/approvals') return { ok: true, data: [] }
      return { ok: false, error: { class: 'unavailable', message: `unexpected ${request.path}` } }
    })
    render(<ApprovalCenter profile={admin} onChanged={() => undefined} focus={{ id: APPROVAL_ID, token: 1 }} />)
    expect(await screen.findByText(/is not waiting any more/)).toBeTruthy()
  })

  it('points at the decided list when the linked approval was already decided', async () => {
    const approved: Approval = { ...approval, status: 'approved', decided_at: '2026-12-07T01:00:00Z', decided_by: admin.profile_id }
    apiMock.mockImplementation(async (request: ApiRequest) => {
      if (request.method === 'GET' && request.path === '/api/approvals?status=pending') return { ok: true, data: [] }
      if (request.method === 'GET' && request.path === '/api/approvals') return { ok: true, data: [approved] }
      return { ok: false, error: { class: 'unavailable', message: `unexpected ${request.path}` } }
    })
    render(<ApprovalCenter profile={admin} onChanged={() => undefined} focus={{ id: APPROVAL_ID, token: 1 }} />)
    expect(await screen.findByText(/was already approved/)).toBeTruthy()
  })

  it('does not flash the missing-approval message while the lists are still loading', async () => {
    apiMock.mockImplementation(
      () => new Promise(() => undefined) // the lists never load during this test
    )
    const { container } = render(
      <ApprovalCenter profile={admin} onChanged={() => undefined} focus={{ id: APPROVAL_ID, token: 1 }} />
    )
    await waitFor(() => expect(container.querySelector('[aria-busy="true"]')).toBeTruthy()) // loading, not finished
    expect(screen.queryByText(/is not waiting any more/)).toBeNull()
    expect(screen.queryByText(/was already/)).toBeNull()
  })
})

describe('approval decision controls by role', () => {
  it('offers Approve, Reject and Edit to a member', async () => {
    render(<ApprovalCenter profile={member} onChanged={() => undefined} />)
    await screen.findByRole('article', { name: 'Post the agenda in Slack' })
    expect(screen.getByRole('button', { name: /Approve/ })).toBeTruthy()
    expect(screen.getByRole('button', { name: /Reject/ })).toBeTruthy()
    expect(screen.getByRole('button', { name: /Edit/ })).toBeTruthy()
  })

  it('keeps every decision control away from an auditor', async () => {
    render(<ApprovalCenter profile={auditor} onChanged={() => undefined} />)
    await screen.findByRole('article', { name: 'Post the agenda in Slack' })
    expect(screen.queryByRole('button', { name: /Approve/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /Reject/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /Edit/ })).toBeNull()
    expect(screen.getByText(/Auditors can review approvals but cannot decide them/)).toBeTruthy()
  })
})
