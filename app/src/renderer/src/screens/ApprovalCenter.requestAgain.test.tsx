/** "Request again" for an expired approval: only for the owner of the run, a new pending request with the identical
 * payload, and never a decision. */
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import type { ApiRequest, Approval, Profile, Run } from '../../../shared/api'
import { admin, approval, APPROVAL_ID, auditor, member, plannedRun } from '../test/fixtures'
import { expiredApproval, FRESH_APPROVAL_ID, freshApproval } from '../test/runFixtures'
import { ApprovalCenter } from './ApprovalCenter'

const apiMock = vi.mocked(window.agentos.api) as unknown as Mock
const decideMock = vi.mocked(window.agentos.decide) as unknown as Mock
const REQUEST_AGAIN_PATH = `/api/approvals/${APPROVAL_ID}/request-again`

/** Serves an expired request of `owner`'s run; after "Request again" the new request is pending. */
function serve(owner: Profile, history: Approval[] = [expiredApproval]): void {
  let asked = false
  const run: Run = { ...plannedRun, profile_id: owner.profile_id }
  apiMock.mockImplementation(async (request: ApiRequest) => {
    if (request.method === 'GET' && request.path === '/api/approvals?status=pending')
      return { ok: true, data: asked ? [freshApproval] : [] }
    if (request.method === 'GET' && request.path === '/api/approvals')
      return { ok: true, data: asked ? [freshApproval, ...history] : history }
    if (request.method === 'GET' && request.path.startsWith('/api/runs?')) return { ok: true, data: [run] }
    if (request.method === 'POST' && request.path === REQUEST_AGAIN_PATH) {
      asked = true
      return { ok: true, data: freshApproval }
    }
    return { ok: false, error: { class: 'unavailable', message: `unexpected ${request.path}` } }
  })
}

function requestAgainCalls(): ApiRequest[] {
  return apiMock.mock.calls.map(([request]) => request as ApiRequest).filter((r) => r.path === REQUEST_AGAIN_PATH)
}

beforeEach(() => serve(admin))

describe('request again', () => {
  it('asks again for an expired request of your own run, then selects the new pending request', async () => {
    const user = userEvent.setup()
    serve(member)
    render(<ApprovalCenter profile={member} onChanged={() => undefined} />)
    const button = await screen.findByRole('button', { name: /Request again/ })
    expect(screen.getByText(/Same exact payload; it still needs your approval/)).toBeTruthy()

    await user.click(button)
    await waitFor(() => expect(requestAgainCalls()).toHaveLength(1))
    expect(requestAgainCalls()[0]).toMatchObject({ method: 'POST', profileId: member.profile_id })
    expect(await screen.findByText(/identical payload and still needs your approval/)).toBeTruthy()

    const card = await screen.findByRole('article', { name: approval.payload.title })
    expect(card.getAttribute('data-approval-id')).toBe(FRESH_APPROVAL_ID)
    expect(screen.getByText(/Asked again for an expired request/, { selector: 'article span' })).toBeTruthy()
    await waitFor(() => expect(card.className).toContain('is-highlighted'))
    await waitFor(() => expect(document.activeElement).toBe(card))
    expect(decideMock).not.toHaveBeenCalled()
  })

  it('is not offered for another profile’s run, even to an Admin', async () => {
    serve(member)
    render(<ApprovalCenter profile={admin} onChanged={() => undefined} />)
    await screen.findByRole('region', { name: 'Decided' })
    await waitFor(() => expect(apiMock.mock.calls.some(([r]) => (r as ApiRequest).path.startsWith('/api/runs?'))).toBe(true))
    expect(screen.queryByRole('button', { name: /Request again/ })).toBeNull()
  })

  it('is not offered for a request that did not expire', async () => {
    serve(admin, [{ ...expiredApproval, status: 'rejected' }])
    render(<ApprovalCenter profile={admin} onChanged={() => undefined} />)
    await screen.findByRole('region', { name: 'Decided' })
    expect(screen.queryByRole('button', { name: /Request again/ })).toBeNull()
  })

  it('is not offered to an auditor', async () => {
    serve(auditor)
    render(<ApprovalCenter profile={auditor} onChanged={() => undefined} />)
    await screen.findByRole('region', { name: 'Decided' })
    expect(screen.queryByRole('button', { name: /Request again/ })).toBeNull()
  })

  it('is not offered twice for the same expired request', async () => {
    serve(admin, [{ ...freshApproval, status: 'rejected' }, expiredApproval])
    render(<ApprovalCenter profile={admin} onChanged={() => undefined} />)
    await screen.findByRole('region', { name: 'Decided' })
    expect(screen.queryByRole('button', { name: /Request again/ })).toBeNull()
    expect(screen.getByText(/Asked again for an expired request/)).toBeTruthy()
  })

  it('shows the reason when the backend refuses', async () => {
    const user = userEvent.setup()
    serve(admin)
    const served = apiMock.getMockImplementation()
    apiMock.mockImplementation(async (request: ApiRequest) =>
      request.path === REQUEST_AGAIN_PATH
        ? { ok: false, error: { class: 'conflict', message: 'Only an expired request whose action never ran can be asked again.' } }
        : served?.(request)
    )
    render(<ApprovalCenter profile={admin} onChanged={() => undefined} />)
    await user.click(await screen.findByRole('button', { name: /Request again/ }))
    expect(await screen.findByText(/whose action never ran/)).toBeTruthy()
    expect(decideMock).not.toHaveBeenCalled()
  })
})
