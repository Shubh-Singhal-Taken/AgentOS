/** Settings & Governance: policy history and restore (Admin only), and deleting a profile by typing its exact name. */
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import type { ApiRequest } from '../../../shared/api'
import { admin, auditor, member } from '../test/fixtures'
import { policyVersions, settingsData } from '../test/governanceFixtures'
import { RolesSection } from './GovernanceSections'
import { PolicyHistory } from './PolicyHistory'

const apiMock = vi.mocked(window.agentos.api) as unknown as Mock

function sent(method: string, path: string): ApiRequest | undefined {
  return apiMock.mock.calls
    .map(([request]) => request as ApiRequest)
    .find((request) => request.method === method && request.path === path)
}

describe('policy history', () => {
  beforeEach(() => {
    apiMock.mockImplementation(async (request: ApiRequest) => {
      if (request.method === 'GET' && request.path === '/api/settings/policy/history') return { ok: true, data: policyVersions }
      if (request.method === 'POST' && request.path === '/api/settings/policy/restore/2') {
        return { ok: true, data: { note: null, settings: settingsData(true, 4) } }
      }
      if (request.method === 'POST' && request.path === '/api/settings/policy/restore/1') {
        return { ok: false, error: { class: 'conflict', message: 'Version 1 cannot be restored: unknown tool' } }
      }
      return { ok: false, error: { class: 'unavailable', message: `unexpected ${request.path}` } }
    })
  })

  it('lists versions newest first with who changed them and what was restored', async () => {
    render(<PolicyHistory data={settingsData(false)} profileId={auditor.profile_id} profiles={[admin]} onRestored={() => undefined} />)
    const items = await screen.findAllByRole('listitem')
    expect(items.map((item) => item.querySelector('b')?.textContent)).toEqual(['Version 3', 'Version 2', 'Version 1'])
    expect(items[0].textContent).toMatch(/by Ada Admin · restored from v1/)
    expect(items[0].textContent).toMatch(/In force/)
    expect(items[1].textContent).toMatch(/by A removed profile/)
    expect(items[2].textContent).toMatch(/by AgentOS/)
    expect(screen.getByText(/Version 3 is in force/)).toBeTruthy()
  })

  it('offers Restore only to an Admin', async () => {
    render(<PolicyHistory data={settingsData(false)} profileId={member.profile_id} profiles={[admin]} onRestored={() => undefined} />)
    await screen.findAllByRole('listitem')
    expect(screen.queryByRole('button', { name: /Restore/ })).toBeNull()
  })

  it('restores a version through its path and reports the new version', async () => {
    const user = userEvent.setup()
    const onRestored = vi.fn()
    render(<PolicyHistory data={settingsData(true)} profileId={admin.profile_id} profiles={[admin]} onRestored={onRestored} />)
    expect(screen.queryByRole('button', { name: 'Restore version 3' })).toBeNull() // the version in force
    await user.click(await screen.findByRole('button', { name: 'Restore version 2' }))
    expect(await screen.findByText(/Version 2 restored as version 4/)).toBeTruthy()
    expect(sent('POST', '/api/settings/policy/restore/2')).toBeTruthy()
    expect(onRestored).toHaveBeenCalledWith(4)
  })

  it('shows why a version cannot be restored', async () => {
    const user = userEvent.setup()
    render(<PolicyHistory data={settingsData(true)} profileId={admin.profile_id} profiles={[admin]} onRestored={() => undefined} />)
    await user.click(await screen.findByRole('button', { name: 'Restore version 1' }))
    expect((await screen.findByRole('alert')).textContent).toMatch(/cannot be restored: unknown tool/)
  })
})

describe('deleting a profile', () => {
  beforeEach(() => {
    apiMock.mockImplementation(async (request: ApiRequest) => {
      if (request.method === 'DELETE' && request.path === `/api/profiles/${admin.profile_id}`) {
        return { ok: false, error: { class: 'conflict', message: 'The last Admin cannot be deleted.' } }
      }
      if (request.method === 'DELETE' && request.path === `/api/profiles/${member.profile_id}`) {
        return { ok: true, data: { profile_id: member.profile_id, profiles: [admin] } }
      }
      return { ok: false, error: { class: 'unavailable', message: `unexpected ${request.path}` } }
    })
  })

  it('is not offered to anyone who cannot edit', () => {
    render(<RolesSection profile={member} profiles={[admin, member]} canEdit={false} onChanged={() => undefined} />)
    expect(screen.queryByRole('button', { name: /Delete profile/ })).toBeNull()
  })

  it('keeps the delete button disabled until the exact name is typed, then deletes and refreshes', async () => {
    const user = userEvent.setup()
    const onChanged = vi.fn()
    render(<RolesSection profile={admin} profiles={[admin, member]} canEdit onChanged={onChanged} />)
    await user.click(screen.getByRole('button', { name: `Delete profile ${member.display_name}` }))
    const confirm = screen.getByRole('button', { name: 'Delete profile' }) as HTMLButtonElement
    expect(screen.getByText(/runs, memory, team directory and recommendations/)).toBeTruthy()
    expect(confirm.disabled).toBe(true)

    const field = screen.getByLabelText(`Type ${member.display_name} to confirm`)
    await user.type(field, 'milo member')
    expect(confirm.disabled).toBe(true) // close is not enough
    await user.clear(field)
    await user.type(field, member.display_name)
    expect(confirm.disabled).toBe(false)

    await user.click(confirm)
    expect(await screen.findByText(`${member.display_name} was deleted. Their audit history stays in the log.`)).toBeTruthy()
    expect(sent('DELETE', `/api/profiles/${member.profile_id}`)?.body).toEqual({ confirm_name: member.display_name })
    await waitFor(() => expect(onChanged).toHaveBeenCalled())
  })

  it('shows the backend refusal for the last Admin and keeps the confirmation open', async () => {
    const user = userEvent.setup()
    render(<RolesSection profile={admin} profiles={[admin, member]} canEdit onChanged={() => undefined} />)
    await user.click(screen.getByRole('button', { name: `Delete profile ${admin.display_name}` }))
    expect(screen.getByText(/This is your own profile/)).toBeTruthy()
    await user.type(screen.getByLabelText(`Type ${admin.display_name} to confirm`), admin.display_name)
    await user.click(screen.getByRole('button', { name: 'Delete profile' }))
    expect((await screen.findByRole('alert')).textContent).toMatch(/The last Admin cannot be deleted/)
    expect(screen.getByRole('button', { name: 'Delete profile' })).toBeTruthy()
  })

  it('Keep profile closes the confirmation without deleting', async () => {
    const user = userEvent.setup()
    render(<RolesSection profile={admin} profiles={[admin, member]} canEdit onChanged={() => undefined} />)
    const trigger = screen.getByRole('button', { name: `Delete profile ${member.display_name}` })
    await user.click(trigger)
    await user.click(screen.getByRole('button', { name: 'Keep profile' }))
    expect(screen.queryByRole('button', { name: 'Delete profile' })).toBeNull()
    expect(document.activeElement).toBe(trigger)
    expect(apiMock.mock.calls.some(([request]) => (request as ApiRequest).method === 'DELETE')).toBe(false)
  })
})
