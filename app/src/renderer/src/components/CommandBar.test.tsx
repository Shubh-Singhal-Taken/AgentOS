/** Component tests for the global command bar: shortcuts, focus handling, navigation, and goal submission. */
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import type { ApiRequest, Run } from '../../../shared/api'
import { auditor, admin, ADMIN_ID, llm, plannedRun, RUN_ID } from '../test/fixtures'
import { NAV, Shell } from './Shell'

const apiMock = vi.mocked(window.agentos.api) as unknown as Mock

beforeEach(() => {
  window.location.hash = ''
  apiMock.mockImplementation(async () => ({ ok: false, error: { class: 'unavailable', message: 'No answer was stubbed.' } }))
})

function renderShell(profile: typeof admin = admin) {
  return render(
    <Shell
      route="command"
      version="0.1.0"
      llm={llm}
      profile={profile}
      profiles={[profile]}
      pendingApprovals={0}
      onSwitchProfile={() => undefined}
    >
      <textarea aria-label="Screen note" />
      <button type="button">Screen control</button>
    </Shell>
  )
}

const goalField = (): HTMLTextAreaElement => screen.getByLabelText('Goal, or part of a screen name') as HTMLTextAreaElement

describe('command bar shortcuts and focus', () => {
  it('opens with Ctrl+K and closes with Escape', async () => {
    const user = userEvent.setup()
    renderShell()
    expect(screen.queryByRole('dialog', { name: 'Command bar' })).toBeNull()
    await user.keyboard('{Control>}k{/Control}')
    expect(screen.getByRole('dialog', { name: 'Command bar' })).toBeTruthy()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog', { name: 'Command bar' })).toBeNull()
  })

  it('opens with Cmd+K as well', async () => {
    const user = userEvent.setup()
    renderShell()
    await user.keyboard('{Meta>}k{/Meta}')
    expect(screen.getByRole('dialog', { name: 'Command bar' })).toBeTruthy()
  })

  it('does not open while the user types a plain k, but does open on Ctrl+K inside a field', async () => {
    const user = userEvent.setup()
    renderShell()
    const note = screen.getByLabelText('Screen note')
    await user.type(note, 'keep working')
    expect(screen.queryByRole('dialog', { name: 'Command bar' })).toBeNull()
    await user.keyboard('{Control>}k{/Control}')
    expect(screen.getByRole('dialog', { name: 'Command bar' })).toBeTruthy()
  })

  it('returns focus to the trigger button when closed with Escape', async () => {
    const user = userEvent.setup()
    renderShell()
    const trigger = screen.getByRole('button', { name: /Jump to/ })
    await user.click(trigger)
    expect(screen.getByRole('dialog', { name: 'Command bar' })).toBeTruthy()
    await user.keyboard('{Escape}')
    expect(document.activeElement).toBe(trigger)
  })

  it('returns focus to the control the user came from when closed', async () => {
    const user = userEvent.setup()
    renderShell()
    const note = screen.getByLabelText('Screen note')
    note.focus()
    await user.keyboard('{Control>}k{/Control}')
    expect(document.activeElement).not.toBe(note)
    await user.keyboard('{Escape}')
    expect(document.activeElement).toBe(note)
  })
})

describe('command bar keyboard handling while open', () => {
  it('opens focused on the goal field, moves to the screen list with arrows and back', async () => {
    const user = userEvent.setup()
    renderShell()
    await user.keyboard('{Control>}k{/Control}')
    expect(document.activeElement).toBe(goalField())
    await user.keyboard('{ArrowDown}')
    // Home is the first screen in the rail, so it is the first row.
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Home' }))
    await user.keyboard('{ArrowUp}')
    expect(document.activeElement).toBe(goalField())
  })

  it('keeps Tab inside the dialog at both ends', async () => {
    const user = userEvent.setup()
    renderShell()
    await user.keyboard('{Control>}k{/Control}')
    const field = goalField()
    await user.type(field, 'settings')
    const row = screen.getByRole('button', { name: 'Settings & Governance' })
    row.focus()
    await user.keyboard('{Tab}')
    expect(document.activeElement).toBe(field) // wrapped from the last row back to the field
    await user.keyboard('{Shift>}{Tab}{/Shift}')
    expect(document.activeElement).toBe(row) // wrapped from the field back to the last row
  })
})

describe('command bar navigation', () => {
  it('navigates to every primary screen', async () => {
    const user = userEvent.setup()
    renderShell()
    for (const item of NAV) {
      await user.keyboard('{Control>}k{/Control}')
      await user.click(screen.getByRole('button', { name: item.label }))
      expect(window.location.hash).toBe(`#${item.id}`)
      expect(screen.queryByRole('dialog', { name: 'Command bar' })).toBeNull()
    }
  })

  it('filters the screen list as the user types', async () => {
    const user = userEvent.setup()
    renderShell()
    await user.keyboard('{Control>}k{/Control}')
    await user.type(goalField(), 'audit')
    expect(screen.getByRole('button', { name: 'Audit Logs' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Dashboard' })).toBeNull()
  })
})

describe('command bar goal submission', () => {
  it('submits the goal, opens the run in the Execution Workspace, and never starts it', async () => {
    apiMock.mockImplementation(async (request: ApiRequest) => {
      if (request.method === 'POST' && request.path === '/api/runs') return { ok: true, data: plannedRun }
      return { ok: false, error: { class: 'unavailable', message: `unexpected ${request.path}` } }
    })
    const user = userEvent.setup()
    renderShell()
    await user.keyboard('{Control>}k{/Control}')
    await user.type(goalField(), 'Summarise #atlas-dev and the Atlas notes')
    await user.keyboard('{Enter}')
    await waitFor(() => expect(window.location.hash).toBe(`#workspace/${RUN_ID}`))
    expect(apiMock).toHaveBeenCalledWith(
      expect.objectContaining({
        method: 'POST',
        path: '/api/runs',
        body: { goal_text: 'Summarise #atlas-dev and the Atlas notes' },
        profileId: ADMIN_ID
      })
    )
    const started = apiMock.mock.calls.some(([request]) => String((request as ApiRequest).path).endsWith('/start'))
    expect(started).toBe(false)
  })

  it('auditors cannot submit goals and are told why', async () => {
    const user = userEvent.setup()
    renderShell(auditor)
    await user.keyboard('{Control>}k{/Control}')
    expect(screen.queryByLabelText('Goal, or part of a screen name')).toBeNull()
    expect(screen.getByText(/Auditors can review runs and the audit log, but cannot submit goals/)).toBeTruthy()
    const search = screen.getByLabelText('Part of a screen name') as HTMLTextAreaElement
    await user.type(search, 'Post an announcement everywhere')
    await user.keyboard('{Enter}')
    expect(apiMock).not.toHaveBeenCalled()
    expect(window.location.hash).toBe('')
  })

  it('keeps the goal text when the backend is unreachable', async () => {
    apiMock.mockImplementation(async () => ({
      ok: false,
      error: { class: 'unavailable', message: 'AgentOS backend did not respond.' }
    }))
    const user = userEvent.setup()
    renderShell()
    await user.keyboard('{Control>}k{/Control}')
    await user.type(goalField(), 'The goal I do not want to retype')
    await user.keyboard('{Enter}')
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('AgentOS backend did not respond.')
    await user.keyboard('{Escape}')
    await user.keyboard('{Control>}k{/Control}')
    expect(goalField().value).toBe('The goal I do not want to retype')
  })

  it('keeps the goal text when the bridge throws', async () => {
    apiMock.mockRejectedValueOnce(new TypeError('fetch failed'))
    const user = userEvent.setup()
    renderShell()
    await user.keyboard('{Control>}k{/Control}')
    await user.type(goalField(), 'Goal during an outage')
    await user.keyboard('{Enter}')
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('fetch failed')
    await user.keyboard('{Escape}')
    await user.keyboard('{Control>}k{/Control}')
    expect(goalField().value).toBe('Goal during an outage')
  })

  it('explains a rejected plan and keeps the goal text', async () => {
    const failed: Run = { ...plannedRun, status: 'FAILED', errors: ['Step S1 uses a tool that does not exist.'] }
    apiMock.mockImplementation(async (request: ApiRequest) => {
      if (request.method === 'POST' && request.path === '/api/runs') return { ok: true, data: failed }
      return { ok: false, error: { class: 'unavailable', message: `unexpected ${request.path}` } }
    })
    const user = userEvent.setup()
    renderShell()
    await user.keyboard('{Control>}k{/Control}')
    await user.type(goalField(), 'A goal the planner rejects')
    await user.keyboard('{Enter}')
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('could not build a valid plan')
    expect(alert.textContent).toContain('Step S1 uses a tool that does not exist.')
    expect(window.location.hash).toBe('')
    await user.keyboard('{Escape}')
    await user.keyboard('{Control>}k{/Control}')
    expect(goalField().value).toBe('A goal the planner rejects')
  })

  it('answers a clarifying question and opens the returned plan', async () => {
    const clarifying: Run = {
      ...plannedRun,
      status: 'CLARIFYING',
      clarifying_question: 'Which week should the sync land in?'
    }
    apiMock.mockImplementation(async (request: ApiRequest) => {
      if (request.method === 'POST' && request.path === '/api/runs') return { ok: true, data: clarifying }
      if (request.method === 'POST' && request.path === `/api/runs/${RUN_ID}/clarifications`)
        return { ok: true, data: plannedRun }
      return { ok: false, error: { class: 'unavailable', message: `unexpected ${request.path}` } }
    })
    const user = userEvent.setup()
    renderShell()
    await user.keyboard('{Control>}k{/Control}')
    await user.type(goalField(), 'Set up a sync')
    await user.keyboard('{Enter}')
    expect(await screen.findByText('Which week should the sync land in?')).toBeTruthy()
    await user.type(screen.getByLabelText('Your answer'), 'Next Tuesday')
    await user.click(screen.getByRole('button', { name: 'Answer and plan' }))
    await waitFor(() => expect(window.location.hash).toBe(`#workspace/${RUN_ID}`))
    expect(apiMock).toHaveBeenNthCalledWith(
      2,
      expect.objectContaining({ path: `/api/runs/${RUN_ID}/clarifications`, body: { answer: 'Next Tuesday' } })
    )
  })
})
