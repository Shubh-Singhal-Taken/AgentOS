/**
 * Home: a chat-first conversation. Goals are planned inside one 'home' thread, nothing runs until Run is pressed, a run
 * is followed in place (progress, inline approvals through the native-confirmed decide path, the result), and each
 * finished run is recorded once as an agent turn.
 */
import { StrictMode } from 'react'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import type { ApiRequest, Approval, FinalReport, Recommendation, Run, Thread, Turn } from '../../../shared/api'
import { ReadyApp } from '../App'
import { useHashRoute } from '../components/Shell'
import { entriesFromTurns, outcomeText, partOfDay } from '../components/home/model'
import { EXAMPLE_GOALS } from '../lib/examples'
import { admin, ADMIN_ID, approval, APPROVAL_ID, auditor, llm, plannedRun, RUN_ID } from '../test/fixtures'
import { step } from '../test/runFixtures'
import { Home } from './Home'

const apiMock = vi.mocked(window.agentos.api) as unknown as Mock
const decideMock = window.agentos.decide as unknown as Mock
const THREAD_ID = 'e'.repeat(32)
const POLL_MS = 15

const homeThread: Thread = {
  thread_id: THREAD_ID,
  surface: 'home',
  title: 'Atlas notes',
  created_at: '2026-12-26T09:00:00Z',
  last_active_at: '2026-12-26T09:05:00Z',
  turn_count: 2
}

const report: FinalReport = {
  status: 'SUCCEEDED',
  headline: 'Summarised 14 messages from #atlas-dev.',
  counts: { succeeded: 1 },
  actions: [],
  results: [{ key: 'S1', title: 'Read #atlas-dev', text: 'Pricing moved to Q1.' }],
  not_done: []
}
const running: Run = {
  ...plannedRun,
  status: 'RUNNING',
  started_at: '2026-12-26T09:01:00Z',
  steps: [step('S1', { title: 'Read #atlas-dev', agent: 'communication', status: 'running' })]
}
const succeeded: Run = {
  ...running,
  status: 'SUCCEEDED',
  finished_at: '2026-12-26T09:02:00Z',
  steps: [step('S1', { title: 'Read #atlas-dev', agent: 'communication', status: 'succeeded' })],
  final_report: report
}
const waiting: Run = {
  ...running,
  status: 'WAITING_FOR_APPROVAL',
  steps: [step('S3', { title: 'Post the agenda in Slack', status: 'awaiting_approval', requires_approval: true })]
}

/** A week with nothing in it: the week line stays hidden. */
const quietWeek = {
  period: { start: '2026-12-20', end: '2026-12-27', days: 7 },
  runs: { succeeded: 0, partly_succeeded: 0, failed: 0, total: 0 },
  steps_automated: 0,
  approvals_given: 0,
  estimated_minutes_saved: 0,
  by_tool: [],
  is_estimate: true,
  method: 'Estimated from per-step minutes.'
}

type Reply = unknown
const FAIL = Symbol('fail')
const fail = (message: string): Reply => ({ [FAIL]: message })

/** A stub backend: `routes` answers first, then the defaults for a new Home conversation. */
function backend(routes: (request: ApiRequest) => Reply = () => undefined): void {
  apiMock.mockImplementation(async (request: ApiRequest) => {
    const data = routes(request) ?? defaults(request)
    if (data === undefined) return { ok: false, error: { class: 'unavailable', message: `Not stubbed: ${request.path}` } }
    if (typeof data === 'object' && data !== null && FAIL in data) {
      return { ok: false, error: { class: 'validation', message: (data as Record<symbol, string>)[FAIL] } }
    }
    return { ok: true, data }
  })
}

function defaults(request: ApiRequest): Reply {
  if (request.method === 'GET' && request.path.startsWith('/api/threads?')) return []
  if (request.method === 'GET' && request.path === '/api/recommendations') return []
  if (request.method === 'GET' && request.path === '/api/brief') return { enabled: false, time: '08:30', last: null }
  if (request.method === 'GET' && request.path === '/api/stats/week') return quietWeek
  if (request.method === 'POST' && request.path === '/api/threads') return { ...homeThread, title: null, turn_count: 0 }
  if (request.method === 'POST' && request.path === '/api/runs') return { ...plannedRun, thread_turn: null }
  if (request.method === 'GET' && request.path === `/api/threads/${THREAD_ID}`) return { thread: homeThread, turns: [] }
  if (request.method === 'POST' && request.path === `/api/threads/${THREAD_ID}/turns`) return { turn_id: 't9' }
  if (request.method === 'GET' && request.path === `/api/runs/${RUN_ID}/feedback`) return null
  if (request.method === 'GET' && request.path === '/api/approvals?status=pending') return []
  return undefined
}

const calls = (method: string, path: string): ApiRequest[] =>
  apiMock.mock.calls.map(([request]) => request as ApiRequest).filter((r) => r.method === method && r.path === path)
const composer = (): HTMLTextAreaElement => screen.getByLabelText('Message AgentOS') as HTMLTextAreaElement

/** Home under the real hash route, as ReadyApp renders it, with a short poll interval. */
function RoutedHome({ profile = admin }: { profile?: typeof admin }) {
  const { param } = useHashRoute()
  return <Home profile={profile} llm={llm} threadId={param} pollMs={POLL_MS} />
}

async function sendGoal(text: string): Promise<ReturnType<typeof userEvent.setup>> {
  const user = userEvent.setup()
  await user.type(composer(), `${text}{Enter}`)
  return user
}

beforeEach(() => {
  window.location.hash = ''
  backend()
})

describe('Home as the default screen', () => {
  it('opens on Home with a greeting by name', async () => {
    render(<ReadyApp version="0.1.0" llm={llm} profile={admin} profiles={[admin]} onSwitchProfile={() => undefined} onReload={() => undefined} />)
    const greeting = await screen.findByRole('heading', { level: 1, name: /^Good (morning|afternoon|evening), Ada$/ })
    expect(greeting).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Home' }).getAttribute('aria-current')).toBe('page')
    expect(screen.getByRole('heading', { name: 'Control room' })).toBeTruthy()
  })

  it('greets by the time of day', () => {
    expect(partOfDay(8)).toBe('Good morning')
    expect(partOfDay(13)).toBe('Good afternoon')
    expect(partOfDay(20)).toBe('Good evening')
    expect(partOfDay(2)).toBe('Good evening')
  })
})

describe('empty state', () => {
  it('fills the composer from a suggestion without submitting anything', async () => {
    const rec: Recommendation = { goal_text: 'Summarise #atlas-dev', goal_key: 'k1', runs: 3, last_at: '2026-12-25T00:00:00Z', matched_by: 'words' }
    backend((r) => (r.path === '/api/recommendations' ? [rec] : undefined))
    const user = userEvent.setup()
    render(<RoutedHome />)

    await user.click(await screen.findByRole('button', { name: /Summarise #atlas-dev/ }))

    expect(composer().value).toBe('Summarise #atlas-dev')
    expect(document.activeElement).toBe(composer())
    expect(screen.getByText('Asked 3 times before')).toBeTruthy()
    expect(calls('POST', '/api/runs')).toHaveLength(0)
    expect(calls('POST', '/api/threads')).toHaveLength(0)
  })

  it('offers example goals when there are no suggestions yet', async () => {
    render(<RoutedHome />)
    for (const goal of EXAMPLE_GOALS) expect(await screen.findByRole('button', { name: goal })).toBeTruthy()
  })
})

describe('sending goals', () => {
  it('plans on Enter inside a new home thread, then reuses that thread for follow-ups', async () => {
    render(<RoutedHome />)

    const user = await sendGoal('Summarise #atlas-dev')
    expect(await screen.findByRole('button', { name: 'Run plan' })).toBeTruthy()
    expect(calls('POST', '/api/threads')).toHaveLength(1)
    expect(calls('POST', '/api/threads')[0]).toMatchObject({ body: { surface: 'home' }, profileId: ADMIN_ID })
    expect(calls('POST', '/api/runs')[0].body).toEqual({ goal_text: 'Summarise #atlas-dev', thread_id: THREAD_ID, context: [] })
    expect(window.location.hash).toBe(`#home/${THREAD_ID}`)
    expect(composer().value).toBe('')
    expect(document.activeElement).toBe(composer())
    expect(screen.queryByText('Using this conversation’s context')).toBeNull()

    await user.type(composer(), 'Send it to Alex too{Enter}')
    await waitFor(() => expect(calls('POST', '/api/runs')).toHaveLength(2))
    expect(calls('POST', '/api/threads')).toHaveLength(1)
    expect(calls('POST', '/api/runs')[1].body).toMatchObject({ thread_id: THREAD_ID })
    expect(await screen.findByText('Using this conversation’s context')).toBeTruthy()
  })

  it('adds a new line on Shift+Enter instead of sending', async () => {
    const user = userEvent.setup()
    render(<RoutedHome />)
    await user.type(composer(), 'First line{Shift>}{Enter}{/Shift}second line')
    expect(composer().value).toBe('First line\nsecond line')
    expect(calls('POST', '/api/runs')).toHaveLength(0)
  })

  it('shows the backend error and keeps the text for another try', async () => {
    backend((r) => (r.method === 'POST' && r.path === '/api/runs' ? fail('The planner is offline.') : undefined))
    render(<RoutedHome />)

    await sendGoal('Summarise #atlas-dev')

    expect((await screen.findByRole('alert')).textContent).toContain('The planner is offline.')
    expect(composer().value).toBe('Summarise #atlas-dev')
  })

  it('does not let an Auditor submit goals, and says why', () => {
    render(<RoutedHome profile={auditor} />)
    expect(composer().disabled).toBe(true)
    expect((screen.getByRole('button', { name: 'Send' }) as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByText(/Auditors can read conversations/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'New conversation' })).toBeNull()
  })
})

describe('the plan', () => {
  it('asks the clarifying question inline and sends the answer for the same run', async () => {
    backend((r) => {
      if (r.method === 'POST' && r.path === '/api/runs') {
        return { ...plannedRun, status: 'CLARIFYING', clarifying_question: 'Which week?', thread_turn: null }
      }
      if (r.path === `/api/runs/${RUN_ID}/clarifications`) return plannedRun
      return undefined
    })
    render(<RoutedHome />)

    const user = await sendGoal('Set up the Atlas sync')
    await user.type(await screen.findByLabelText('Which week?'), 'Next week{Enter}')

    expect(await screen.findByRole('button', { name: 'Run plan' })).toBeTruthy()
    expect(calls('POST', `/api/runs/${RUN_ID}/clarifications`)[0].body).toEqual({ answer: 'Next week' })
  })

  it('starts the run only when Run plan is clicked', async () => {
    backend((r) => (r.path === `/api/runs/${RUN_ID}/start` ? running : r.path === `/api/runs/${RUN_ID}` ? running : undefined))
    render(<RoutedHome />)

    const user = await sendGoal('Summarise #atlas-dev')
    const run = await screen.findByRole('button', { name: 'Run plan' })
    expect(calls('POST', `/api/runs/${RUN_ID}/start`)).toHaveLength(0)

    await user.click(run)

    await waitFor(() => expect(calls('POST', `/api/runs/${RUN_ID}/start`)).toHaveLength(1))
  })
})

describe('a running goal', () => {
  /** Start the plan, then have the run move through `sequence` on each check (the last answer repeats). */
  async function runThrough(sequence: Run[], extra: (r: ApiRequest) => Reply = () => undefined) {
    let checks = 0
    backend((r) => {
      if (r.path === `/api/runs/${RUN_ID}/start`) return running
      if (r.method === 'GET' && r.path === `/api/runs/${RUN_ID}`) return sequence[Math.min(checks++, sequence.length - 1)]
      return extra(r)
    })
    render(<RoutedHome />)
    const user = await sendGoal('Summarise #atlas-dev')
    await user.click(await screen.findByRole('button', { name: 'Run plan' }))
    return user
  }

  it('shows each step with its agent and status while polling, and stops polling once the run ends', async () => {
    await runThrough([running, running, succeeded])

    const progress = await screen.findByRole('region', { name: 'Run progress' })
    expect(within(progress).getByText('Read #atlas-dev')).toBeTruthy()
    expect(within(progress).getByText('Communication')).toBeTruthy()
    expect(within(progress).getAllByText('Running').length).toBeGreaterThan(0)

    expect(await screen.findByRole('heading', { name: report.headline })).toBeTruthy()
    const checksAtEnd = calls('GET', `/api/runs/${RUN_ID}`).length
    await new Promise((resolve) => setTimeout(resolve, POLL_MS * 8))
    expect(calls('GET', `/api/runs/${RUN_ID}`)).toHaveLength(checksAtEnd)
  })

  it('records one agent turn with the outcome when the run ends, and not twice', async () => {
    await runThrough([running, succeeded, succeeded])

    await waitFor(() => expect(calls('POST', `/api/threads/${THREAD_ID}/turns`)).toHaveLength(1))
    expect(calls('POST', `/api/threads/${THREAD_ID}/turns`)[0].body).toEqual({
      role: 'agent',
      content: outcomeText(succeeded),
      run_id: RUN_ID
    })
    expect(outcomeText(succeeded)).toBe(`Succeeded: ${report.headline}`)
    await new Promise((resolve) => setTimeout(resolve, POLL_MS * 8))
    expect(calls('POST', `/api/threads/${THREAD_ID}/turns`)).toHaveLength(1)
  })

  it('does not record the outcome when the thread already has a reply for that run', async () => {
    const existing: Turn = { turn_id: 't2', thread_id: THREAD_ID, seq: 2, role: 'agent', content: 'Succeeded', run_id: RUN_ID, context: [], created_at: '2026-12-26T09:03:00Z' }
    await runThrough([succeeded], (r) => (r.method === 'GET' && r.path === `/api/threads/${THREAD_ID}` ? { thread: homeThread, turns: [existing] } : undefined))

    await waitFor(() => expect(calls('GET', `/api/threads/${THREAD_ID}`).length).toBeGreaterThan(0))
    await new Promise((resolve) => setTimeout(resolve, POLL_MS * 4))
    expect(calls('POST', `/api/threads/${THREAD_ID}/turns`)).toHaveLength(0)
  })

  it('rates the finished run with Helpful', async () => {
    const user = await runThrough([succeeded], (r) =>
      r.method === 'POST' && r.path === `/api/runs/${RUN_ID}/feedback` ? { rating: 'up', note: '' } : undefined
    )

    await user.click(await screen.findByRole('button', { name: 'Helpful' }))

    await waitFor(() => expect(calls('POST', `/api/runs/${RUN_ID}/feedback`)).toHaveLength(1))
    expect(calls('POST', `/api/runs/${RUN_ID}/feedback`)[0].body).toEqual({ rating: 'up', note: '' })
    expect(screen.getByRole('button', { name: 'Not helpful' })).toBeTruthy()
  })

  it('shows the run’s approval inline, focuses it, and approves through the native-confirmed decide path', async () => {
    const otherRuns: Approval = { ...approval, approval_id: '3'.repeat(32), run_id: '4'.repeat(32), payload: { ...approval.payload, title: 'Another run’s request' } }
    decideMock.mockResolvedValue({ ok: true, data: { ...approval, status: 'approved' } })
    const user = await runThrough([waiting], (r) =>
      r.method === 'GET' && r.path === '/api/approvals?status=pending' ? [approval, otherRuns] : undefined
    )

    const title = await screen.findByRole('heading', { name: 'Post the agenda in Slack' })
    const card = title.closest('article') as HTMLElement
    expect(within(card).getByText('Slack')).toBeTruthy()
    expect(within(card).getByText('High-impact')).toBeTruthy()
    expect(screen.queryByText('Another run’s request')).toBeNull()
    await waitFor(() => expect(document.activeElement).toBe(card))

    await user.click(within(card).getByRole('button', { name: /Approve/ }))

    await waitFor(() => expect(decideMock).toHaveBeenCalledTimes(1))
    expect(decideMock).toHaveBeenCalledWith({
      profileId: ADMIN_ID,
      approvalId: APPROVAL_ID,
      decision: 'approve',
      payloadHash: approval.payload_hash
    })
    const decisionsOnGenericChannel = apiMock.mock.calls.filter(([r]) => (r as ApiRequest).path.includes('/decision'))
    expect(decisionsOnGenericChannel).toHaveLength(0)
  })
})

describe('earlier conversations', () => {
  it('opens a past conversation from the list and shows its turns', async () => {
    const turns: Turn[] = [
      { turn_id: 't1', thread_id: THREAD_ID, seq: 1, role: 'user', content: 'Find the Atlas notes', run_id: RUN_ID, context: [], created_at: '2026-12-26T09:00:00Z' },
      { turn_id: 't2', thread_id: THREAD_ID, seq: 2, role: 'agent', content: 'Succeeded: Found 3 notes in Q3.', run_id: RUN_ID, context: [], created_at: '2026-12-26T09:02:00Z' }
    ]
    backend((r) => {
      if (r.method === 'GET' && r.path.startsWith('/api/threads?')) return [homeThread, { ...homeThread, thread_id: 'f'.repeat(32), surface: 'overlay', title: 'Overlay chat' }]
      if (r.method === 'GET' && r.path === `/api/threads/${THREAD_ID}`) return { thread: homeThread, turns }
      return undefined
    })
    const user = userEvent.setup()
    render(<RoutedHome />)

    const conversations = await screen.findByRole('navigation', { name: 'Conversations' })
    expect(within(conversations).queryByText('Overlay chat')).toBeNull()
    await user.click(await within(conversations).findByRole('link', { name: /Atlas notes/ }))

    expect(await screen.findByText('Find the Atlas notes')).toBeTruthy()
    expect(screen.getByText('Succeeded: Found 3 notes in Q3.')).toBeTruthy()
    expect(window.location.hash).toBe(`#home/${THREAD_ID}`)
    // An answered goal is history: its run is not fetched or followed again.
    expect(calls('GET', `/api/runs/${RUN_ID}`)).toHaveLength(0)
  })

  it('shows each recorded reply right under the goal it answers, even when a later goal came first', () => {
    const later = 'c'.repeat(32)
    const turn = (seq: number, role: 'user' | 'agent', content: string, runId: string): Turn => ({
      turn_id: `t${seq}`, thread_id: THREAD_ID, seq, role, content, run_id: runId, context: [], created_at: '2026-12-26T09:00:00Z'
    })
    const entries = entriesFromTurns([
      turn(1, 'user', 'First goal', RUN_ID),
      turn(2, 'user', 'Second goal', later),
      turn(3, 'agent', 'Succeeded: second', later),
      turn(4, 'agent', 'Succeeded: first', RUN_ID)
    ])
    expect(entries.map((e) => e.text)).toEqual(['First goal', 'Succeeded: first', 'Second goal', 'Succeeded: second'])
    expect(entries.filter((e) => e.kind === 'user' && e.live)).toHaveLength(0)
  })

  it('does not take over another conversation opened while a new one is being created', async () => {
    const otherId = '7'.repeat(32)
    const other: Turn = { turn_id: 'o1', thread_id: otherId, seq: 1, role: 'agent', content: 'Reply in the other conversation', run_id: null, context: [], created_at: '2026-12-26T09:00:00Z' }
    let createThread: (value: unknown) => void = () => undefined
    apiMock.mockImplementation((request: ApiRequest) => {
      if (request.method === 'POST' && request.path === '/api/threads') {
        return new Promise((resolve) => {
          createThread = resolve
        })
      }
      if (request.method === 'GET' && request.path === `/api/threads/${otherId}`) {
        return Promise.resolve({ ok: true, data: { thread: { ...homeThread, thread_id: otherId }, turns: [other] } })
      }
      const data = defaults(request)
      return Promise.resolve(data === undefined ? { ok: false, error: { class: 'unavailable', message: 'x' } } : { ok: true, data })
    })
    render(<RoutedHome />)

    await sendGoal('Summarise #atlas-dev')
    await waitFor(() => expect(calls('POST', '/api/threads')).toHaveLength(1))
    window.location.hash = `#home/${otherId}`
    expect(await screen.findByText('Reply in the other conversation')).toBeTruthy()
    createThread({ ok: true, data: { ...homeThread, title: null, turn_count: 0 } })

    // The goal still goes to its new thread, but the open conversation and the URL stay where the person went.
    await waitFor(() => expect(calls('POST', '/api/runs')).toHaveLength(1))
    await new Promise((resolve) => setTimeout(resolve, POLL_MS * 4))
    expect(window.location.hash).toBe(`#home/${otherId}`)
    expect(screen.getByText('Reply in the other conversation')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Run plan' })).toBeNull()
  })

  it('resumes a goal left unanswered on reload and records its outcome exactly once (StrictMode)', async () => {
    const unanswered: Turn = { turn_id: 't1', thread_id: THREAD_ID, seq: 1, role: 'user', content: 'Summarise #atlas-dev', run_id: RUN_ID, context: [], created_at: '2026-12-26T09:00:00Z' }
    window.location.hash = `#home/${THREAD_ID}`
    backend((r) => {
      if (r.method === 'GET' && r.path === `/api/threads/${THREAD_ID}`) return { thread: homeThread, turns: [unanswered] }
      if (r.method === 'GET' && r.path === `/api/runs/${RUN_ID}`) return succeeded
      return undefined
    })
    render(
      <StrictMode>
        <RoutedHome />
      </StrictMode>
    )

    expect(await screen.findByRole('heading', { name: report.headline })).toBeTruthy()
    await waitFor(() => expect(calls('POST', `/api/threads/${THREAD_ID}/turns`)).toHaveLength(1))
    await new Promise((resolve) => setTimeout(resolve, POLL_MS * 8))
    expect(calls('POST', `/api/threads/${THREAD_ID}/turns`)).toHaveLength(1)
  })
})
