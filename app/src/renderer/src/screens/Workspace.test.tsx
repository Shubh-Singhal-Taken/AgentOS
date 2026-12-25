/** Execution Workspace W07 views: queued runs, resource limits, replan history, memory used and deleting a run. */
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import type { ApiRequest, ApiResult, Run } from '../../../shared/api'
import { admin, auditor, member, plannedRun, RUN_ID } from '../test/fixtures'
import { limitedRun, memoryUsed, queuedRun, replannedRun, resources } from '../test/runFixtures'
import { Workspace } from './Workspace'

const apiMock = vi.mocked(window.agentos.api) as unknown as Mock
const RUN_PATH = `/api/runs/${RUN_ID}`

function serve(run: Run, extra: (request: ApiRequest) => ApiResult<unknown> | null = () => null): void {
  apiMock.mockImplementation(async (request: ApiRequest) => {
    const answer = extra(request)
    if (answer) return answer
    if (request.method === 'GET' && request.path === RUN_PATH) return { ok: true, data: run }
    if (request.method === 'GET' && request.path === `${RUN_PATH}/memory`) return { ok: true, data: [] }
    return { ok: false, error: { class: 'unavailable', message: `unexpected ${request.method} ${request.path}` } }
  })
}

function deleteCalls(): ApiRequest[] {
  return apiMock.mock.calls.map(([request]) => request as ApiRequest).filter((r) => r.method === 'DELETE')
}

beforeEach(() => {
  window.location.hash = `#workspace/${RUN_ID}`
  serve(plannedRun)
})

describe('queued run', () => {
  it('explains that the run waits for a free slot and starts by itself, and keeps Cancel', async () => {
    serve(queuedRun)
    render(<Workspace profile={admin} runId={RUN_ID} />)
    expect(await screen.findByText(/this run is waiting for a free slot/i)).toBeTruthy()
    expect(screen.getByText(/starts automatically as soon as another finishes/)).toBeTruthy()
    expect(screen.getByRole('button', { name: /Cancel run/ })).toBeTruthy()
  })
})

describe('resources', () => {
  it('says which limit stopped the run', async () => {
    serve(limitedRun)
    render(<Workspace profile={admin} runId={RUN_ID} />)
    expect(await screen.findByText('This run stopped because it reached its limit of 50 tool calls.')).toBeTruthy()
    expect(screen.getByText(/Nothing else was run or sent/)).toBeTruthy()
  })

  it('shows limits against usage and never invents token numbers', async () => {
    serve({ ...plannedRun, status: 'SUCCEEDED', resources })
    render(<Workspace profile={admin} runId={RUN_ID} />)
    const panel = await screen.findByRole('region', { name: 'Resources used' })
    expect(within(panel).getByText('1 min 5 s of 10 min')).toBeTruthy()
    expect(within(panel).getByText('12 of 50')).toBeTruthy()
    expect(within(panel).getByText(/Not reported by the provider/)).toBeTruthy()
    expect(screen.queryByText(/This run stopped because/)).toBeNull()
  })

  it('shows reported token counts against the budget', async () => {
    const usage = { ...resources.usage, token_usage_available: true, input_tokens: 900, output_tokens: 300, total_tokens: 1200 }
    serve({ ...plannedRun, status: 'SUCCEEDED', resources: { ...resources, usage } })
    render(<Workspace profile={admin} runId={RUN_ID} />)
    const panel = await screen.findByRole('region', { name: 'Resources used' })
    expect(within(panel).getByText(/^1,200 of 20,000/)).toBeTruthy()
    expect(within(panel).queryByText(/Not reported/)).toBeNull()
  })
})

describe('replans', () => {
  it('lists each replan and marks the replaced step without hiding it', async () => {
    serve(replannedRun)
    render(<Workspace profile={admin} runId={RUN_ID} />)
    const history = await screen.findByRole('region', { name: 'Replan history' })
    expect(within(history).getByText('Replan 1')).toBeTruthy()
    expect(within(history).getByText('Completed')).toBeTruthy()
    expect(within(history).getByText(/another source is used/)).toBeTruthy()
    expect(within(history).getByText('S1R1')).toBeTruthy()

    const steps = screen.getByRole('region', { name: 'Steps' })
    expect(within(steps).getByText('Search the original source')).toBeTruthy()
    expect(within(steps).getByText('Replaced by replan 1')).toBeTruthy()
    expect(within(steps).getByText('Added by replan 1')).toBeTruthy()
  })
})

describe('memory used', () => {
  it('shows content, or says the memory is forgotten or hidden', async () => {
    serve(plannedRun, (request) =>
      request.path === `${RUN_PATH}/memory` ? { ok: true, data: memoryUsed } : null
    )
    render(<Workspace profile={admin} runId={RUN_ID} />)
    const panel = await screen.findByRole('region', { name: 'Memory used' })
    expect(within(panel).getByText('Prefers summaries as bullet points')).toBeTruthy()
    expect(within(panel).getByText(/Forgotten/)).toBeTruthy()
    expect(within(panel).getByText(/Hidden/)).toBeTruthy()
  })
})

describe('delete run', () => {
  it('asks for an in-app confirmation, deletes, then returns to the run list', async () => {
    const user = userEvent.setup()
    const confirmSpy = vi.spyOn(window, 'confirm')
    serve({ ...plannedRun, status: 'SUCCEEDED' }, (request) =>
      request.method === 'DELETE' ? { ok: true, data: { run_id: RUN_ID, removed: {} } } : null
    )
    render(<Workspace profile={admin} runId={RUN_ID} />)
    await user.click(await screen.findByRole('button', { name: 'Delete run…' }))
    expect(deleteCalls()).toHaveLength(0)
    expect(screen.getByText(/audit log keeps its history/)).toBeTruthy()

    await user.click(screen.getByRole('button', { name: 'Yes, delete the run' }))
    await waitFor(() => expect(deleteCalls()).toHaveLength(1))
    expect(deleteCalls()[0]).toMatchObject({ method: 'DELETE', path: RUN_PATH, profileId: admin.profile_id })
    await waitFor(() => expect(window.location.hash).toBe('#workspace'))
    expect(confirmSpy).not.toHaveBeenCalled()
  })

  it('keeps the run when the confirmation is declined', async () => {
    const user = userEvent.setup()
    serve({ ...plannedRun, status: 'SUCCEEDED' })
    render(<Workspace profile={admin} runId={RUN_ID} />)
    await user.click(await screen.findByRole('button', { name: 'Delete run…' }))
    await user.click(screen.getByRole('button', { name: 'Keep the run' }))
    expect(deleteCalls()).toHaveLength(0)
    expect(screen.getByRole('button', { name: 'Delete run…' })).toBeTruthy()
  })

  it('shows the backend message when the run is still in progress', async () => {
    const user = userEvent.setup()
    serve({ ...plannedRun, status: 'SUCCEEDED' }, (request) =>
      request.method === 'DELETE'
        ? { ok: false, error: { class: 'conflict', message: 'A run that is in progress cannot be deleted.' } }
        : null
    )
    render(<Workspace profile={admin} runId={RUN_ID} />)
    await user.click(await screen.findByRole('button', { name: 'Delete run…' }))
    await user.click(screen.getByRole('button', { name: 'Yes, delete the run' }))
    expect(await screen.findByText('A run that is in progress cannot be deleted.')).toBeTruthy()
    expect(window.location.hash).toBe(`#workspace/${RUN_ID}`)
  })

  it('is hidden from someone who does not own the run, even an Admin of another profile', async () => {
    serve({ ...plannedRun, status: 'SUCCEEDED', profile_id: member.profile_id })
    render(<Workspace profile={admin} runId={RUN_ID} />)
    await screen.findByText(plannedRun.goal_text)
    expect(screen.queryByRole('button', { name: /Delete run/ })).toBeNull()
  })

  it('is hidden from an auditor', async () => {
    serve({ ...plannedRun, status: 'SUCCEEDED', profile_id: auditor.profile_id })
    render(<Workspace profile={auditor} runId={RUN_ID} />)
    await screen.findByText(plannedRun.goal_text)
    expect(screen.queryByRole('button', { name: /Delete run/ })).toBeNull()
  })

  it('is hidden while the run is in progress', async () => {
    serve(queuedRun)
    render(<Workspace profile={admin} runId={RUN_ID} />)
    await screen.findByText(/this run is waiting for a free slot/i)
    expect(screen.queryByRole('button', { name: /Delete run/ })).toBeNull()
  })
})
