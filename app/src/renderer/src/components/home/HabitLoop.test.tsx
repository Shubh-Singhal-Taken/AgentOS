/**
 * The rest of the habit loop on Home: the week line (hidden when empty, minutes always marked as an estimate), "Due
 * now" suggestions, and the notification for a brief prepared on schedule while the app is open.
 */
import { render, renderHook, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import type { ApiRequest, BriefRecord, BriefState, Recommendation, WeekStats } from '../../../../shared/api'
import { admin } from '../../test/fixtures'
import { EmptyState } from './EmptyState'
import { useBriefWatch } from './useBriefWatch'
import { WeekStrip } from './WeekStrip'

const apiMock = vi.mocked(window.agentos.api) as unknown as Mock
const notifyMock = window.agentos.notify as unknown as Mock
const METHOD = 'Each verified step counts the minutes you set for its tool (default 3). It is an estimate.'

function week(total: number): WeekStats {
  return {
    period: { start: '2026-12-21', end: '2026-12-27', days: 7 },
    runs: { succeeded: total, partly_succeeded: 0, failed: 0, total },
    steps_automated: total * 4,
    approvals_given: 1,
    estimated_minutes_saved: total * 12,
    by_tool: [],
    is_estimate: true,
    method: METHOD
  }
}

function answer(route: string, data: () => unknown): void {
  apiMock.mockImplementation(async (request: ApiRequest) =>
    request.method === 'GET' && request.path === route
      ? { ok: true, data: data() }
      : { ok: false, error: { class: 'unavailable', message: `Not stubbed: ${request.path}` } }
  )
}

describe('the week line', () => {
  it('stays hidden in a week with no tasks', async () => {
    answer('/api/stats/week', () => week(0))
    const { container } = render(<WeekStrip profileId={admin.profile_id} />)
    await waitFor(() => expect(apiMock).toHaveBeenCalled())
    expect(container.textContent).toBe('')
  })

  it('counts the week and always marks the minutes as an estimate, with how it is worked out', async () => {
    answer('/api/stats/week', () => week(4))
    const user = userEvent.setup()
    render(<WeekStrip profileId={admin.profile_id} />)

    const minutes = await screen.findByText('≈ 48 min saved (estimate)')
    expect(minutes.getAttribute('title')).toBe(METHOD)
    expect(screen.getByText(/4 tasks · 16 steps automated · 1 approval/)).toBeTruthy()
    await user.click(screen.getByText('How is this worked out?'))
    expect(screen.getByText(METHOD)).toBeTruthy()
  })

  it('says so when the week cannot be loaded', async () => {
    apiMock.mockImplementation(async () => ({ ok: false, error: { class: 'unavailable', message: 'Backend is restarting.' } }))
    render(<WeekStrip profileId={admin.profile_id} />)
    expect(await screen.findByText(/Backend is restarting\./)).toBeTruthy()
  })
})

describe('suggestions with a time pattern', () => {
  const base: Omit<Recommendation, 'goal_text' | 'goal_key'> = { runs: 5, last_at: '2026-12-25T00:00:00Z', matched_by: 'words' }
  const due: Recommendation = {
    ...base,
    goal_text: 'Send the weekly status',
    goal_key: 'k1',
    pattern: { weekday: 'Sunday', part_of_day: 'morning', due_now: true, reason: 'You usually run this on Sundays in the morning.' }
  }
  const later: Recommendation = {
    ...base,
    goal_text: 'Summarise #atlas-dev',
    goal_key: 'k2',
    pattern: { weekday: 'Friday', part_of_day: 'evening', due_now: false, reason: 'You usually run this on Fridays in the evening.' }
  }
  const plain: Recommendation = { ...base, goal_text: 'Plan the offsite', goal_key: 'k3', runs: 2 }

  it('tags due goals, explains each pattern, and a tap only fills the composer', async () => {
    const onPick = vi.fn()
    const user = userEvent.setup()
    render(<EmptyState displayName="Ada Admin" recommendations={[due, later, plain]} canSubmit onPick={onPick} />)

    const dueButton = screen.getByRole('button', { name: /Send the weekly status/ })
    expect(dueButton.textContent).toContain('Due now')
    expect(dueButton.textContent).toContain('You usually run this on Sundays in the morning.')
    expect(dueButton.textContent).not.toContain('Asked 5 times before')
    const laterButton = screen.getByRole('button', { name: /Summarise #atlas-dev/ })
    expect(laterButton.textContent).not.toContain('Due now')
    expect(laterButton.textContent).toContain('You usually run this on Fridays in the evening.')
    expect(screen.getByRole('button', { name: /Plan the offsite/ }).textContent).toContain('Asked 2 times before')
    expect(screen.getAllByText('Due now')).toHaveLength(1)

    await user.click(dueButton)
    expect(onPick).toHaveBeenCalledWith('Send the weekly status')
  })
})

describe('morning brief notification', () => {
  const POLL_MS = 15
  const record = (at: string, trigger: BriefRecord['trigger']): BriefRecord => ({
    date: '2026-12-27',
    run_id: null,
    thread_id: 'f'.repeat(32),
    outcome: 'needs_review',
    note: 'Slack is not connected.',
    at,
    trigger
  })
  let current: BriefState

  beforeEach(() => {
    current = { enabled: true, time: '08:30', last: record('2026-12-26T08:30:00Z', 'schedule') }
    answer('/api/brief', () => current)
  })

  const pollsSoFar = (): number => apiMock.mock.calls.length
  async function nextPoll(): Promise<void> {
    const before = pollsSoFar()
    await waitFor(() => expect(pollsSoFar()).toBeGreaterThan(before + 1))
  }

  it('notifies once for a new brief prepared on schedule, not for the one there at start', async () => {
    renderHook(() => useBriefWatch(admin, POLL_MS))
    await nextPoll()
    expect(notifyMock).not.toHaveBeenCalled()

    current = { ...current, last: record('2026-12-27T08:30:00Z', 'schedule') }
    await waitFor(() => expect(notifyMock).toHaveBeenCalledTimes(1))
    expect(notifyMock).toHaveBeenCalledWith({
      title: 'Your brief needs a look · AgentOS', // never "ready" for a brief where nothing ran
      body: 'Nothing has run yet: Slack is not connected.'
    })
    await nextPoll()
    expect(notifyMock).toHaveBeenCalledTimes(1)
  })

  it('waits for a brief being prepared to finish before notifying, once', async () => {
    renderHook(() => useBriefWatch(admin, POLL_MS))
    await nextPoll()

    current = { ...current, last: { ...record('2026-12-27T08:30:00Z', 'schedule'), outcome: 'preparing' } }
    await nextPoll()
    expect(notifyMock).not.toHaveBeenCalled()

    current = { ...current, last: record('2026-12-27T08:30:00Z', 'schedule') }
    await waitFor(() => expect(notifyMock).toHaveBeenCalledTimes(1))
    await nextPoll()
    expect(notifyMock).toHaveBeenCalledTimes(1)
  })

  it('does not notify for a brief prepared by hand', async () => {
    renderHook(() => useBriefWatch(admin, POLL_MS))
    await nextPoll()

    current = { ...current, last: record('2026-12-27T09:00:00Z', 'manual') }
    await nextPoll()
    await nextPoll()
    expect(notifyMock).not.toHaveBeenCalled()
  })

  it('notifies for the first scheduled brief when there was none at start', async () => {
    current = { enabled: true, time: '08:30', last: null }
    renderHook(() => useBriefWatch(admin, POLL_MS))
    await nextPoll()
    expect(notifyMock).not.toHaveBeenCalled()

    current = { ...current, last: record('2026-12-27T08:30:00Z', 'schedule') }
    await waitFor(() => expect(notifyMock).toHaveBeenCalledTimes(1))
  })
})
