/**
 * The morning brief on Home's new conversation: turning it on, each outcome of today's brief, opening a brief's
 * conversation through the #home/<thread id> route, preparing one now, and errors shown in the backend's words.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import type { ApiRequest, BriefOutcome, BriefRecord, BriefState, Thread } from '../../../../shared/api'
import { Home } from '../../screens/Home'
import { admin, auditor, llm } from '../../test/fixtures'
import { useHashRoute } from '../Shell'
import { localDate } from './brief'

const apiMock = vi.mocked(window.agentos.api) as unknown as Mock
const BRIEF_THREAD = 'f'.repeat(32)
const TODAY = localDate(new Date())

const briefThread: Thread = {
  thread_id: BRIEF_THREAD,
  surface: 'home',
  title: 'Morning brief · Sun 27 Dec',
  created_at: '2026-12-27T08:30:00Z',
  last_active_at: '2026-12-27T08:30:00Z',
  turn_count: 1
}

function record(outcome: BriefOutcome, note = '', overrides: Partial<BriefRecord> = {}): BriefRecord {
  return { date: TODAY, run_id: null, thread_id: BRIEF_THREAD, outcome, note, at: '2026-12-27T08:30:05Z', trigger: 'schedule', ...overrides }
}

type Answer = { data: unknown } | { error: string } | undefined
const ok = (data: unknown): Answer => ({ data })
const fail = (error: string): Answer => ({ error })

/** A stub backend: `routes` answers first (it may wait), then the defaults for a new Home conversation. */
function backend(brief: BriefState, routes: (request: ApiRequest) => Answer | Promise<Answer> = () => undefined): void {
  apiMock.mockImplementation(async (request: ApiRequest) => {
    const answer = (await routes(request)) ?? defaults(request, brief)
    if (answer === undefined) return { ok: false, error: { class: 'unavailable', message: `Not stubbed: ${request.path}` } }
    if ('error' in answer) return { ok: false, error: { class: 'validation', message: answer.error } }
    return { ok: true, data: answer.data }
  })
}

function defaults(request: ApiRequest, brief: BriefState): Answer {
  if (request.method === 'GET' && request.path.startsWith('/api/threads?')) return ok([])
  if (request.method === 'GET' && request.path === '/api/recommendations') return ok([])
  if (request.method === 'GET' && request.path === '/api/stats/week') return fail('Not needed here.')
  if (request.method === 'GET' && request.path === '/api/brief') return ok(brief)
  if (request.method === 'GET' && request.path === `/api/threads/${BRIEF_THREAD}`) return ok({ thread: briefThread, turns: [] })
  return undefined
}

const calls = (method: string, path: string): ApiRequest[] =>
  apiMock.mock.calls.map(([request]) => request as ApiRequest).filter((r) => r.method === method && r.path.startsWith(path))

function RoutedHome({ profile = admin }: { profile?: typeof admin }) {
  const { param } = useHashRoute()
  return <Home profile={profile} llm={llm} threadId={param} pollMs={15} />
}

const OFF: BriefState = { enabled: false, time: '08:30', last: null }
const ON: BriefState = { enabled: true, time: '08:30', last: null }

beforeEach(() => {
  window.location.hash = ''
})

describe('turning the brief on', () => {
  it('saves the chosen time and then shows when the next brief comes', async () => {
    backend(OFF, (r) => (r.method === 'PUT' && r.path === '/api/brief' ? ok({ enabled: true, time: '07:15', last: null }) : undefined))
    const user = userEvent.setup()
    render(<RoutedHome />)

    expect(await screen.findByText('Get a brief each morning')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Time'), { target: { value: '07:15' } })
    await user.click(screen.getByRole('button', { name: 'Turn on' }))

    expect(await screen.findByText('Next brief at 07:15')).toBeTruthy()
    expect(calls('PUT', '/api/brief').map((r) => r.body)).toEqual([{ enabled: true, time: '07:15' }])
    expect(screen.getByRole('button', { name: 'Prepare now' })).toBeTruthy()
  })

  it('shows the backend’s message when saving fails, and keeps the invitation', async () => {
    backend(OFF, (r) => (r.method === 'PUT' && r.path === '/api/brief' ? fail('time must look like HH:MM') : undefined))
    const user = userEvent.setup()
    render(<RoutedHome />)

    await user.click(await screen.findByRole('button', { name: 'Turn on' }))

    expect((await screen.findByRole('alert')).textContent).toContain('time must look like HH:MM')
    expect(screen.getByText('Get a brief each morning')).toBeTruthy()
  })

  it('turns the brief off from the time settings', async () => {
    backend(ON, (r) => (r.method === 'PUT' && r.path === '/api/brief' ? ok(OFF) : undefined))
    const user = userEvent.setup()
    render(<RoutedHome />)

    await user.click(await screen.findByRole('button', { name: 'Change time or turn off' }))
    await user.click(screen.getByRole('button', { name: 'Turn off' }))

    expect(await screen.findByText('Get a brief each morning')).toBeTruthy()
    expect(calls('PUT', '/api/brief').map((r) => r.body)).toEqual([{ enabled: false, time: '08:30' }])
  })

  it('is not offered to auditors', async () => {
    backend(OFF)
    render(<RoutedHome profile={auditor} />)
    expect(await screen.findByText(/Your profile is read-only/)).toBeTruthy()
    expect(screen.queryByText('Get a brief each morning')).toBeNull()
    expect(calls('GET', '/api/brief')).toHaveLength(0)
  })
})

describe('today’s brief', () => {
  it.each([
    ['auto_ran', '', 'Your morning brief is ready', 'Every step only reads, so it started by itself.'],
    ['needs_review', 'The plan has a step that is not read-only, so nothing ran.', 'Your brief needs a look', 'The plan has a step that is not read-only, so nothing ran.']
  ] as const)('%s: says so and Open opens its conversation', async (outcome, note, title, detail) => {
    backend({ ...ON, last: record(outcome, note) })
    const user = userEvent.setup()
    render(<RoutedHome />)

    expect(await screen.findByText(title)).toBeTruthy()
    expect(screen.getByText(detail)).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Open' }))

    await waitFor(() => expect(window.location.hash).toBe(`#home/${BRIEF_THREAD}`))
    await waitFor(() => expect(calls('GET', `/api/threads/${BRIEF_THREAD}`)).toHaveLength(1))
  })

  it('failed: says it could not be prepared, with the reason, and offers no Open', async () => {
    backend({ ...ON, last: record('failed', 'No AI model is set up.') })
    render(<RoutedHome />)

    expect(await screen.findByText('Today’s brief couldn’t be prepared')).toBeTruthy()
    expect(screen.getByText('No AI model is set up.')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Open' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeTruthy()
  })

  it('treats a brief from an earlier day as not yet prepared today', async () => {
    backend({ ...ON, last: record('auto_ran', '', { date: '2020-01-01' }) })
    render(<RoutedHome />)
    expect(await screen.findByText('Next brief at 08:30')).toBeTruthy()
    expect(screen.queryByText('Your morning brief is ready')).toBeNull()
  })
})

describe('preparing a brief now', () => {
  it('shows a busy state until it is prepared, then opens the new conversation', async () => {
    let finish: (answer: Answer) => void = () => undefined
    const prepared = new Promise<Answer>((resolve) => {
      finish = resolve
    })
    backend(ON, (r) => (r.method === 'POST' && r.path === '/api/brief/run' ? prepared : undefined))
    const user = userEvent.setup()
    render(<RoutedHome />)

    await user.click(await screen.findByRole('button', { name: 'Prepare now' }))

    const busy = screen.getByRole('button', { name: 'Preparing…' }) as HTMLButtonElement
    expect(busy.disabled).toBe(true)
    expect(screen.getByText('Preparing your brief. This can take up to a minute.')).toBeTruthy()
    const listsBefore = calls('GET', '/api/threads?').length

    finish(ok(record('auto_ran', '', { trigger: 'manual' })))

    await waitFor(() => expect(window.location.hash).toBe(`#home/${BRIEF_THREAD}`))
    await waitFor(() => expect(calls('GET', '/api/threads?').length).toBeGreaterThan(listsBefore))
    expect(calls('POST', '/api/brief/run')).toHaveLength(1)
  })

  it('keeps checking a brief the app is preparing in the background, then opens it', async () => {
    const started = record('preparing', '', { trigger: 'manual', thread_id: null })
    let polls = 0
    backend(ON, (r) => {
      if (r.method === 'POST' && r.path === '/api/brief/run') return ok(started)
      if (r.method === 'GET' && r.path === '/api/brief' && calls('POST', '/api/brief/run').length > 0) {
        polls += 1
        const last = polls < 2 ? started : record('needs_review', 'Slack is not connected.', { trigger: 'manual' })
        return ok({ ...ON, last })
      }
      return undefined
    })
    const user = userEvent.setup()
    render(<RoutedHome />)

    await user.click(await screen.findByRole('button', { name: 'Prepare now' }))

    await waitFor(() => expect(window.location.hash).toBe(`#home/${BRIEF_THREAD}`), { timeout: 8_000 })
    expect(polls).toBeGreaterThanOrEqual(2)
  }, 10_000)

  it('shows the backend’s message when it cannot be prepared, and stays put', async () => {
    backend(ON, (r) => (r.method === 'POST' && r.path === '/api/brief/run' ? fail('The backend is busy.') : undefined))
    const user = userEvent.setup()
    render(<RoutedHome />)

    await user.click(await screen.findByRole('button', { name: 'Prepare now' }))

    expect((await screen.findByRole('alert')).textContent).toContain('The backend is busy.')
    expect(window.location.hash).toBe('')
    expect((screen.getByRole('button', { name: 'Prepare now' }) as HTMLButtonElement).disabled).toBe(false)
  })

  it('says so when the brief settings cannot be loaded, and can try again', async () => {
    let attempts = 0
    backend(OFF, (r) => {
      if (r.method !== 'GET' || r.path !== '/api/brief') return undefined
      attempts += 1
      return attempts === 1 ? fail('Database is locked.') : undefined
    })
    const user = userEvent.setup()
    render(<RoutedHome />)

    expect((await screen.findByRole('alert')).textContent).toContain('Database is locked.')
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('Get a brief each morning')).toBeTruthy()
  })
})
