/** Audit Logs filters: each control becomes a backend query parameter, nothing is filtered in the app, and Clear
 * filters returns to the whole log. */
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import type { ApiRequest } from '../../../shared/api'
import { admin, member } from '../test/fixtures'
import { approvalEvent } from '../test/governanceFixtures'
import { AuditLogs } from './AuditLogs'

const apiMock = vi.mocked(window.agentos.api) as unknown as Mock
const WHOLE_LOG = '/api/audit?limit=200'

function auditPaths(): string[] {
  return apiMock.mock.calls
    .map(([request]) => request as ApiRequest)
    .filter((request) => request.method === 'GET' && request.path.startsWith('/api/audit'))
    .map((request) => request.path)
}

const lastAuditPath = (): string | undefined => auditPaths().at(-1)

beforeEach(() => {
  apiMock.mockImplementation(async (request: ApiRequest) => {
    if (request.path === WHOLE_LOG) return { ok: true, data: [approvalEvent] }
    if (request.path.startsWith('/api/audit?')) return { ok: true, data: [] }
    if (request.path.startsWith('/api/runs')) return { ok: true, data: [] }
    return { ok: false, error: { class: 'unavailable', message: `unexpected ${request.path}` } }
  })
})

describe('audit log filters', () => {
  it('asks the backend for the chosen event type, actor and outcome', async () => {
    const user = userEvent.setup()
    render(<AuditLogs profile={admin} profiles={[admin, member]} runId={null} />)
    await waitFor(() => expect(lastAuditPath()).toBe(WHOLE_LOG))

    await user.selectOptions(screen.getByLabelText('Event type'), 'approval.')
    await waitFor(() => expect(lastAuditPath()).toBe('/api/audit?event_type=approval.&limit=200'))

    await user.selectOptions(screen.getByLabelText('By'), 'agent:')
    await waitFor(() => expect(lastAuditPath()).toBe('/api/audit?event_type=approval.&actor=agent%3A&limit=200'))

    await user.selectOptions(screen.getByLabelText('Outcome'), 'rejected')
    await waitFor(() =>
      expect(lastAuditPath()).toBe('/api/audit?event_type=approval.&actor=agent%3A&outcome=rejected&limit=200')
    )
  })

  it('filters by a profile', async () => {
    const user = userEvent.setup()
    render(<AuditLogs profile={admin} profiles={[admin, member]} runId={null} />)
    await user.selectOptions(screen.getByLabelText('By'), member.display_name)
    await waitFor(() => expect(lastAuditPath()).toBe(`/api/audit?actor=profile%3A${member.profile_id}&limit=200`))
  })

  it('searches free text on Enter and says when nothing matches', async () => {
    const user = userEvent.setup()
    render(<AuditLogs profile={admin} profiles={[admin]} runId={null} />)
    await user.type(screen.getByLabelText('Contains text'), 'atlas notes{Enter}')
    await waitFor(() => expect(lastAuditPath()).toBe('/api/audit?q=atlas%20notes&limit=200'))
    expect(await screen.findByText(/No events match these filters/)).toBeTruthy()
    expect(screen.getByText(/0 events match these filters/)).toBeTruthy()
  })

  it('Clear filters resets every control and loads the whole log again', async () => {
    const user = userEvent.setup()
    render(<AuditLogs profile={admin} profiles={[admin]} runId={null} />)
    await user.selectOptions(screen.getByLabelText('Outcome'), 'failed')
    await user.type(screen.getByLabelText('Contains text'), 'slack{Enter}')
    await waitFor(() => expect(lastAuditPath()).toBe('/api/audit?outcome=failed&q=slack&limit=200'))

    await user.click(screen.getByRole('button', { name: 'Clear filters' }))
    await waitFor(() => expect(lastAuditPath()).toBe(WHOLE_LOG))
    expect((screen.getByLabelText('Outcome') as HTMLSelectElement).value).toBe('')
    expect((screen.getByLabelText('Contains text') as HTMLInputElement).value).toBe('')
    expect(screen.queryByRole('button', { name: 'Clear filters' })).toBeNull()
    expect(await screen.findByRole('cell', { name: 'Approved' })).toBeTruthy()
  })
})
