/** The hotkey overlay: plans in one conversation thread, asks before running, and hands the run to the main window. */
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import type { ApiRequest } from '../../../shared/api'
import { admin, ADMIN_ID, auditor, plannedRun, RUN_ID } from '../test/fixtures'
import { Overlay } from './Overlay'

const apiMock = vi.mocked(window.agentos.api) as unknown as Mock
const openRunMock = vi.mocked(window.agentos.openRun)
const THREAD_ID = 'e'.repeat(32)
const thread = {
  thread_id: THREAD_ID,
  surface: 'overlay',
  title: null,
  created_at: '2026-12-26T00:00:00Z',
  last_active_at: '2026-12-26T00:00:00Z',
  turn_count: 0
}

function answer(handler: (request: ApiRequest) => unknown): void {
  apiMock.mockImplementation(async (request: ApiRequest) => {
    const data = handler(request)
    return data === undefined ? { ok: false, error: { class: 'unavailable', message: 'Not stubbed.' } } : { ok: true, data }
  })
}

function standardBackend(): void {
  answer((request) => {
    if (request.method === 'POST' && request.path === '/api/threads') return thread
    if (request.method === 'POST' && request.path === '/api/runs') return { ...plannedRun, thread_turn: null }
    if (request.method === 'POST' && request.path === `/api/runs/${RUN_ID}/start`) return { ...plannedRun, status: 'RUNNING' }
    return undefined
  })
}

const goalBox = (): HTMLTextAreaElement => screen.getByLabelText('What should AgentOS do?') as HTMLTextAreaElement
const calls = (method: string, path: string): ApiRequest[] =>
  apiMock.mock.calls.map(([request]) => request as ApiRequest).filter((r) => r.method === method && r.path === path)

beforeEach(() => {
  standardBackend()
})

describe('Overlay', () => {
  it('plans a goal on Enter inside a new overlay thread and shows the plan', async () => {
    const user = userEvent.setup()
    render(<Overlay profile={admin} />)

    await user.type(goalBox(), 'Summarise #atlas-dev{Enter}')

    expect(await screen.findByRole('button', { name: 'Run plan' })).toBeTruthy()
    expect(calls('POST', '/api/threads')[0]).toMatchObject({ body: { surface: 'overlay' }, profileId: ADMIN_ID })
    expect(calls('POST', '/api/runs')[0].body).toEqual({ goal_text: 'Summarise #atlas-dev', thread_id: THREAD_ID, context: [] })
    expect(goalBox().value).toBe('')
  })

  it('keeps follow-up goals in the same conversation', async () => {
    const user = userEvent.setup()
    render(<Overlay profile={admin} />)

    await user.type(goalBox(), 'Find the Atlas notes{Enter}')
    await screen.findByRole('button', { name: 'Run plan' })
    await user.type(goalBox(), 'Send them to Alex too{Enter}')
    await waitFor(() => expect(calls('POST', '/api/runs')).toHaveLength(2))

    expect(calls('POST', '/api/threads')).toHaveLength(1)
    expect(calls('POST', '/api/runs')[1].body).toMatchObject({ thread_id: THREAD_ID })
  })

  it('adds a new line on Shift+Enter instead of planning', async () => {
    const user = userEvent.setup()
    render(<Overlay profile={admin} />)

    await user.type(goalBox(), 'First line{Shift>}{Enter}{/Shift}second line')

    expect(goalBox().value).toBe('First line\nsecond line')
    expect(calls('POST', '/api/runs')).toHaveLength(0)
  })

  it('runs only when Run is pressed, then hands the run to the main window', async () => {
    const user = userEvent.setup()
    render(<Overlay profile={admin} />)
    await user.type(goalBox(), 'Summarise #atlas-dev{Enter}')
    const run = await screen.findByRole('button', { name: 'Run plan' })
    expect(calls('POST', `/api/runs/${RUN_ID}/start`)).toHaveLength(0)

    await user.click(run)

    await waitFor(() => expect(openRunMock).toHaveBeenCalledWith(RUN_ID))
    expect(calls('POST', `/api/runs/${RUN_ID}/start`)).toHaveLength(1)
  })

  it('asks the clarifying question and sends the answer for the same run', async () => {
    const user = userEvent.setup()
    answer((request) => {
      if (request.path === '/api/threads') return thread
      if (request.path === '/api/runs') {
        return { ...plannedRun, status: 'CLARIFYING', clarifying_question: 'Which week?', thread_turn: null }
      }
      if (request.path === `/api/runs/${RUN_ID}/clarifications`) return plannedRun
      return undefined
    })
    render(<Overlay profile={admin} />)

    await user.type(goalBox(), 'Set up the Atlas sync{Enter}')
    await user.type(await screen.findByLabelText('Which week?'), 'Next week{Enter}')

    expect(await screen.findByRole('button', { name: 'Run plan' })).toBeTruthy()
    expect(calls('POST', `/api/runs/${RUN_ID}/clarifications`)[0].body).toEqual({ answer: 'Next week' })
  })

  it('shows the backend error and keeps the goal for another try', async () => {
    const user = userEvent.setup()
    answer((request) => (request.path === '/api/threads' ? thread : undefined))
    render(<Overlay profile={admin} />)

    await user.type(goalBox(), 'Summarise #atlas-dev{Enter}')

    expect(await screen.findByRole('alert')).toBeTruthy()
    expect(goalBox().value).toBe('Summarise #atlas-dev')
  })

  it('does not let an Auditor submit goals', () => {
    render(<Overlay profile={auditor} />)
    expect(goalBox().disabled).toBe(true)
    expect((screen.getByRole('button', { name: 'Plan' }) as HTMLButtonElement).disabled).toBe(true)
  })
})
