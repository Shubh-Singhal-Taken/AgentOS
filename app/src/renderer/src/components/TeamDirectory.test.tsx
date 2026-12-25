/** The team directory: reporting lines, adding with the backend's validation message shown inline, editing,
 * removing, and the read-only view for auditors. */
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import type { ApiRequest, TeamMember } from '../../../shared/api'
import { admin, auditor } from '../test/fixtures'
import { lead, LEAD_ID, report, REPORT_ID } from '../test/memoryFixtures'
import { hierarchy, TeamDirectory } from './TeamDirectory'

const apiMock = vi.mocked(window.agentos.api) as unknown as Mock
const calls = (): ApiRequest[] => apiMock.mock.calls.map(([request]) => request as ApiRequest)

function stubTeam(members: TeamMember[], post?: (request: ApiRequest) => unknown) {
  apiMock.mockImplementation(async (request: ApiRequest) => {
    if (request.method === 'GET' && request.path === '/api/team') return { ok: true, data: members }
    if (post) return post(request)
    return { ok: false, error: { class: 'unavailable', message: `unexpected ${request.path}` } }
  })
}

beforeEach(() => stubTeam([report, lead]))

describe('team directory', () => {
  it('shows each report under their manager with the manager named in Reports to', async () => {
    render(<TeamDirectory profileId={admin.profile_id} canEdit />)
    const table = await screen.findByRole('table', { name: 'Team members' })
    const rows = within(table).getAllByRole('row').slice(1) // skip the header row
    expect(rows[0].textContent).toContain('Priya Lead')
    expect(rows[1].textContent).toContain('Sam Report')
    const cells = within(rows[1]).getAllByRole('cell')
    expect(cells[5].textContent).toBe('Priya Lead') // Reports to
    expect(within(rows[0]).getAllByRole('cell')[5].textContent).toBe('—')
    expect(cells[4].textContent).toBe('Europe/London')
  })

  it('orders members by reporting line and keeps loops visible', () => {
    const loopA: TeamMember = { ...lead, member_id: '8'.repeat(32), name: 'Loop A', reports_to: '9'.repeat(32) }
    const loopB: TeamMember = { ...lead, member_id: '9'.repeat(32), name: 'Loop B', reports_to: '8'.repeat(32) }
    const rows = hierarchy([report, lead, loopA, loopB])
    expect(rows.map((r) => [r.member.name, r.depth])).toEqual([
      ['Priya Lead', 0],
      ['Sam Report', 1],
      ['Loop A', 0],
      ['Loop B', 1]
    ])
  })

  it("adds a member and shows the backend's validation message inline", async () => {
    stubTeam([lead], (request) =>
      request.method === 'POST' && request.path === '/api/team'
        ? { ok: false, error: { class: 'validation', message: 'Use a time zone name such as Europe/London or Asia/Kolkata.' } }
        : { ok: false, error: { class: 'unavailable', message: 'unexpected' } }
    )
    const user = userEvent.setup()
    render(<TeamDirectory profileId={admin.profile_id} canEdit />)
    await screen.findByRole('table', { name: 'Team members' })
    expect((screen.getByRole('button', { name: 'Add member' }) as HTMLButtonElement).disabled).toBe(true) // name required
    await user.type(screen.getByLabelText('Name (required)'), 'Noor New')
    await user.type(screen.getByLabelText('Time zone'), 'Mars/Base')
    await user.selectOptions(screen.getByLabelText('Reports to'), LEAD_ID)
    await user.click(screen.getByRole('button', { name: 'Add member' }))
    expect((await screen.findByRole('alert')).textContent).toBe('Use a time zone name such as Europe/London or Asia/Kolkata.')
    expect(calls()).toContainEqual(
      expect.objectContaining({
        method: 'POST',
        path: '/api/team',
        body: { name: 'Noor New', role: '', email: null, handle: null, timezone: 'Mars/Base', reports_to: LEAD_ID }
      })
    )
    expect((screen.getByLabelText('Name (required)') as HTMLInputElement).value).toBe('Noor New') // kept for fixing
  })

  it('edits a member without offering them as their own manager', async () => {
    stubTeam([report, lead], (request) =>
      request.method === 'POST' && request.path === `/api/team/${REPORT_ID}`
        ? { ok: true, data: { ...report, role: 'Senior engineer' } }
        : { ok: false, error: { class: 'unavailable', message: 'unexpected' } }
    )
    const user = userEvent.setup()
    render(<TeamDirectory profileId={admin.profile_id} canEdit />)
    await user.click(await screen.findByRole('button', { name: 'Edit Sam Report' }))
    const managers = within(screen.getByLabelText('Reports to')).getAllByRole('option').map((o) => o.textContent)
    expect(managers).toEqual(['Nobody', 'Priya Lead'])
    const role = screen.getByLabelText('Role')
    await user.clear(role)
    await user.type(role, 'Senior engineer')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))
    expect(await screen.findByText('Saved the changes to Sam Report.')).toBeTruthy()
    expect(calls()).toContainEqual(
      expect.objectContaining({ method: 'POST', path: `/api/team/${REPORT_ID}`, body: expect.objectContaining({ role: 'Senior engineer', reports_to: LEAD_ID }) })
    )
  })

  it('removes a member after a confirmation step', async () => {
    stubTeam([report, lead], (request) =>
      request.method === 'DELETE' && request.path === `/api/team/${REPORT_ID}`
        ? { ok: true, data: { deleted: REPORT_ID } }
        : { ok: false, error: { class: 'unavailable', message: 'unexpected' } }
    )
    const user = userEvent.setup()
    render(<TeamDirectory profileId={admin.profile_id} canEdit />)
    await user.click(await screen.findByRole('button', { name: 'Remove Sam Report…' }))
    expect(calls().some((r) => r.method === 'DELETE')).toBe(false) // nothing removed before confirming
    await user.click(screen.getByRole('button', { name: 'Remove' }))
    await waitFor(() => expect(screen.getByText('Removed Sam Report from the team directory.')).toBeTruthy())
    expect(calls()).toContainEqual(expect.objectContaining({ method: 'DELETE', path: `/api/team/${REPORT_ID}` }))
  })

  it('shows an auditor the directory without the form or row actions', async () => {
    render(<TeamDirectory profileId={auditor.profile_id} canEdit={false} />)
    await screen.findByRole('table', { name: 'Team members' })
    expect(screen.queryByRole('button', { name: 'Add member' })).toBeNull()
    expect(screen.queryByRole('button', { name: /Edit/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /Remove/ })).toBeNull()
  })
})
