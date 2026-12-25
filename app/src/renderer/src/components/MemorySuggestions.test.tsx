/** Agent suggestions on the Memory screen: confirm and dismiss call the right routes, errors are shown, auditors
 * cannot decide; and the per-item history panel restores an earlier version. */
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import type { ApiRequest } from '../../../shared/api'
import { admin, auditor, RUN_ID } from '../test/fixtures'
import { activeItem, ITEM_ID, NEW_VERSION_ID, OLD_VERSION_ID, suggestion, SUGGESTION_ID, versions } from '../test/memoryFixtures'
import { Memory } from '../screens/Memory'
import { MemoryHistory, MemoryUsageList } from './MemoryHistory'
import { MemorySuggestions } from './MemorySuggestions'

const apiMock = vi.mocked(window.agentos.api) as unknown as Mock
const unexpected = (request: ApiRequest) => ({ ok: false, error: { class: 'unavailable', message: `unexpected ${request.path}` } })

beforeEach(() => {
  apiMock.mockImplementation(async (request: ApiRequest) => {
    if (request.method === 'POST' && request.path === `/api/memory/${SUGGESTION_ID}/confirm`)
      return { ok: true, data: { ...suggestion, status: 'active' } }
    if (request.method === 'POST' && request.path === `/api/memory/${SUGGESTION_ID}/dismiss`)
      return { ok: true, data: { dismissed: SUGGESTION_ID } }
    return unexpected(request)
  })
})

const calls = (): ApiRequest[] => apiMock.mock.calls.map(([request]) => request as ApiRequest)

describe('memory suggestions', () => {
  it('labels suggestions as not used by planning yet', () => {
    render(<MemorySuggestions suggestions={[suggestion]} profileId={admin.profile_id} canEdit onChanged={() => undefined} />)
    expect(screen.getByRole('heading', { name: 'Suggested by agents' })).toBeTruthy()
    expect(screen.getByText(/Not used by planning yet/)).toBeTruthy()
    expect(screen.getByText('Sam prefers short agendas.')).toBeTruthy()
  })

  it('confirms a suggestion through its confirm route and refreshes the list', async () => {
    const user = userEvent.setup()
    const onChanged = vi.fn()
    render(<MemorySuggestions suggestions={[suggestion]} profileId={admin.profile_id} canEdit onChanged={onChanged} />)
    await user.click(screen.getByRole('button', { name: /^Confirm suggestion/ }))
    expect(await screen.findByRole('status')).toHaveProperty('textContent', 'Confirmed. Planning can recall it from now on.')
    expect(calls()).toContainEqual(
      expect.objectContaining({ method: 'POST', path: `/api/memory/${SUGGESTION_ID}/confirm`, profileId: admin.profile_id })
    )
    expect(onChanged).toHaveBeenCalled()
  })

  it('dismisses a suggestion through its dismiss route', async () => {
    const user = userEvent.setup()
    render(<MemorySuggestions suggestions={[suggestion]} profileId={admin.profile_id} canEdit onChanged={() => undefined} />)
    await user.click(screen.getByRole('button', { name: /^Dismiss suggestion/ }))
    expect(await screen.findByText('Dismissed. AgentOS will not remember it.')).toBeTruthy()
    expect(calls()).toContainEqual(expect.objectContaining({ method: 'POST', path: `/api/memory/${SUGGESTION_ID}/dismiss` }))
  })

  it("shows the backend's message when a decision fails", async () => {
    apiMock.mockImplementation(async () => ({ ok: false, error: { class: 'conflict', message: 'This suggestion was already handled.' } }))
    const user = userEvent.setup()
    render(<MemorySuggestions suggestions={[suggestion]} profileId={admin.profile_id} canEdit onChanged={() => undefined} />)
    await user.click(screen.getByRole('button', { name: /^Confirm suggestion/ }))
    expect((await screen.findByRole('alert')).textContent).toBe('This suggestion was already handled.')
  })

  it('shows an auditor the suggestions without Confirm or Dismiss', () => {
    render(<MemorySuggestions suggestions={[suggestion]} profileId={auditor.profile_id} canEdit={false} onChanged={() => undefined} />)
    expect(screen.getByText('Sam prefers short agendas.')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Confirm/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /Dismiss/ })).toBeNull()
    expect(screen.getByText(/Only the owner of this profile can confirm or dismiss them/)).toBeTruthy()
  })

  it('renders nothing when there are no suggestions', () => {
    const { container } = render(
      <MemorySuggestions suggestions={[]} profileId={admin.profile_id} canEdit onChanged={() => undefined} />
    )
    expect(container.innerHTML).toBe('')
  })
})

describe('memory history and usage', () => {
  it('lists earlier versions newest first and restores the chosen one', async () => {
    apiMock.mockImplementation(async (request: ApiRequest) => {
      if (request.method === 'GET' && request.path === `/api/memory/${ITEM_ID}/history`)
        return { ok: true, data: { item: activeItem, versions } }
      if (request.method === 'POST' && request.path === `/api/memory/${ITEM_ID}/restore/${OLD_VERSION_ID}`)
        return { ok: true, data: { ...activeItem, content: 'Atlas launches in January.' } }
      return unexpected(request)
    })
    const user = userEvent.setup()
    const onChanged = vi.fn()
    render(<MemoryHistory itemId={ITEM_ID} profileId={admin.profile_id} canEdit onChanged={onChanged} />)
    const list = await screen.findByRole('list')
    const entries = within(list).getAllByRole('listitem')
    expect(entries[0].textContent).toContain('Atlas launches in February.') // saved later, so listed first
    expect(entries[0].textContent).toContain('Replaced by a restore')
    expect(entries[1].textContent).toContain('Atlas launches in January.')
    expect(entries[1].textContent).toContain('Replaced by an edit')
    await user.click(within(entries[1]).getByRole('button', { name: /^Restore/ }))
    expect(await screen.findByText(/^Restored\./)).toBeTruthy()
    expect(calls()).toContainEqual(
      expect.objectContaining({ method: 'POST', path: `/api/memory/${ITEM_ID}/restore/${OLD_VERSION_ID}` })
    )
    expect(calls()).not.toContainEqual(expect.objectContaining({ path: `/api/memory/${ITEM_ID}/restore/${NEW_VERSION_ID}` }))
    expect(onChanged).toHaveBeenCalled()
  })

  it('says so when an item has no earlier versions, and offers an auditor no Restore', async () => {
    apiMock.mockImplementation(async () => ({ ok: true, data: { item: activeItem, versions: [] } }))
    render(<MemoryHistory itemId={ITEM_ID} profileId={auditor.profile_id} canEdit={false} onChanged={() => undefined} />)
    expect(await screen.findByText('No earlier versions.')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Restore/ })).toBeNull()
  })

  it('lists the runs whose planning used an item, with an empty state', async () => {
    apiMock.mockImplementation(async () => ({
      ok: true,
      data: [{ run_id: RUN_ID, used_at: '2026-12-21T10:00:00Z', goal_text: 'Plan the Atlas launch', status: 'SUCCEEDED' }]
    }))
    render(<MemoryUsageList itemId={ITEM_ID} profileId={admin.profile_id} />)
    const link = await screen.findByRole('link', { name: 'Plan the Atlas launch' })
    expect(link.getAttribute('href')).toBe(`#workspace/${RUN_ID}`)
    expect(screen.getByText('Succeeded')).toBeTruthy()

    apiMock.mockImplementation(async () => ({ ok: true, data: [] }))
    render(<MemoryUsageList itemId={'8'.repeat(32)} profileId={admin.profile_id} />)
    expect(await screen.findByText('No plan has used this item yet.')).toBeTruthy()
  })
})

describe('memory screen wiring', () => {
  it('shows suggestions apart from remembered items and opens an item history on demand', async () => {
    apiMock.mockImplementation(async (request: ApiRequest) => {
      if (request.method === 'GET' && request.path === '/api/memory')
        return { ok: true, data: { items: [activeItem], types: [], search_mode: null, suggestions: [suggestion] } }
      if (request.method === 'GET' && request.path === '/api/team') return { ok: true, data: [] }
      if (request.method === 'GET' && request.path === `/api/memory/${ITEM_ID}/history`)
        return { ok: true, data: { item: activeItem, versions: [] } }
      return unexpected(request)
    })
    const user = userEvent.setup()
    render(<Memory profile={admin} />)
    const suggestions = await screen.findByRole('list', { name: 'Suggestions waiting for a decision' })
    expect(within(suggestions).getByText('Sam prefers short agendas.')).toBeTruthy()
    const remembered = screen.getByRole('region', { name: 'Remembered items' })
    expect(within(remembered).queryByText('Sam prefers short agendas.')).toBeNull()
    const history = within(remembered).getByRole('button', { name: 'History' })
    expect(history.getAttribute('aria-expanded')).toBe('false')
    await user.click(history)
    expect(history.getAttribute('aria-expanded')).toBe('true')
    expect(await within(remembered).findByText('No earlier versions.')).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Team directory' })).toBeTruthy()
  })
})
