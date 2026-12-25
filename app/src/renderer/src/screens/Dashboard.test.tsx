/** Dashboard recommendations: dismiss and snooze call their own paths and show the list the backend returns; auditors
 * get no controls. */
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import type { ApiRequest, Recommendation } from '../../../shared/api'
import { auditor, member } from '../test/fixtures'
import { notesRec, NOTES_KEY, weeklyRec, WEEKLY_KEY } from '../test/governanceFixtures'
import { Dashboard } from './Dashboard'

const apiMock = vi.mocked(window.agentos.api) as unknown as Mock

function answer(recs: Recommendation[], after: Record<string, Recommendation[]>) {
  return async (request: ApiRequest) => {
    const key = `${request.method} ${request.path}`
    if (key === 'GET /api/recommendations') return { ok: true, data: recs }
    if (key in after) return { ok: true, data: after[key] }
    if (request.method === 'GET') return { ok: true, data: [] } // runs, approvals and apps: nothing to show
    return { ok: false, error: { class: 'unavailable', message: `unexpected ${key}` } }
  }
}

function requests(): string[] {
  return apiMock.mock.calls.map(([request]) => `${(request as ApiRequest).method} ${(request as ApiRequest).path}`)
}

beforeEach(() => {
  apiMock.mockImplementation(
    answer([weeklyRec, notesRec], {
      [`POST /api/recommendations/${WEEKLY_KEY}/dismiss`]: [notesRec],
      [`POST /api/recommendations/${NOTES_KEY}/snooze`]: [weeklyRec]
    })
  )
})

describe('recommended goals', () => {
  it('says how each goal was grouped', async () => {
    render(<Dashboard profile={member} />)
    expect(await screen.findByText(/grouped by meaning/)).toBeTruthy()
    expect(screen.getByText(/grouped by words/)).toBeTruthy()
  })

  it('dismisses a goal through its key and shows the list the backend returned', async () => {
    const user = userEvent.setup()
    render(<Dashboard profile={member} />)
    await user.click(await screen.findByRole('button', { name: `Dismiss: ${weeklyRec.goal_text}` }))
    await waitFor(() => expect(screen.queryByRole('button', { name: `Dismiss: ${weeklyRec.goal_text}` })).toBeNull())
    expect(requests()).toContain(`POST /api/recommendations/${WEEKLY_KEY}/dismiss`)
    expect(screen.getByText(notesRec.goal_text)).toBeTruthy()
    expect(screen.getByText(/will not be suggested again/)).toBeTruthy()
  })

  it('snoozes a goal for 7 days', async () => {
    const user = userEvent.setup()
    render(<Dashboard profile={member} />)
    await user.click(await screen.findByRole('button', { name: `Snooze 7 days: ${notesRec.goal_text}` }))
    await waitFor(() => expect(screen.queryByText(notesRec.goal_text)).toBeNull())
    const snooze = apiMock.mock.calls
      .map(([request]) => request as ApiRequest)
      .find((request) => request.path === `/api/recommendations/${NOTES_KEY}/snooze`)
    expect(snooze?.method).toBe('POST')
    expect(snooze?.body).toEqual({ days: 7 })
    expect(screen.getByText(weeklyRec.goal_text)).toBeTruthy()
  })

  it('shows an auditor the goals without any controls', async () => {
    render(<Dashboard profile={auditor} />)
    expect(await screen.findByText(weeklyRec.goal_text)).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Dismiss/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /Snooze/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /Plan it again/ })).toBeNull()
  })
})
