/**
 * Follow one run from a Home conversation. The run is checked every `pollMs` only while it is in progress
 * (POLLED_STATUSES), and its pending approvals only while it waits for one. Polling is a chain of single timeouts that
 * stops at a terminal status, when the component unmounts, or when the run is between steps the person must take
 * (a clarifying question, a plan waiting for Run).
 */
import { useCallback, useEffect, useState } from 'react'
import type { Approval, Run } from '../../../../shared/api'
import { api, describeError, errorMessage } from '../../lib/api'
import { POLLED_STATUSES } from './model'

export interface RunWatch {
  run: Run | null
  /** The run as returned by an action (start, answer), shown at once and followed from there. */
  setRun: (run: Run) => void
  /** This run's pending approvals; empty unless the run is waiting for approval. */
  approvals: Approval[]
  error: string | null
  /** Check the run again now (after a decision, or to retry a failed load). */
  refresh: () => void
}

interface Snapshot {
  run: Run | null
  approvals: Approval[] | null
  error: string | null
}

async function loadSnapshot(profileId: string, runId: string): Promise<Snapshot> {
  try {
    const result = await api.getRun(profileId, runId)
    if (!result.ok || !result.data) return { run: null, approvals: null, error: errorMessage(result, 'Could not load the run.') }
    const run = result.data
    if (run.status !== 'WAITING_FOR_APPROVAL') return { run, approvals: [], error: null }
    const pending = await api.listApprovals(profileId, 'pending')
    if (!pending.ok || !pending.data) {
      return { run, approvals: null, error: errorMessage(pending, 'Could not load the approval request.') }
    }
    return { run, approvals: pending.data.filter((a) => a.run_id === runId), error: null }
  } catch (error: unknown) {
    return { run: null, approvals: null, error: describeError(error) }
  }
}

export function useRunWatch(profileId: string, runId: string, initial: Run | null, pollMs: number): RunWatch {
  const [run, setRunState] = useState<Run | null>(initial)
  const [approvals, setApprovals] = useState<Approval[]>([])
  const [error, setError] = useState<string | null>(null)
  // A run that is not known yet (an earlier conversation) is loaded at once; so is one after refresh().
  const [loadNow, setLoadNow] = useState(initial === null)
  const [tick, setTick] = useState(0)
  const inProgress = run !== null && POLLED_STATUSES.has(run.status)

  useEffect(() => {
    if (!loadNow && !inProgress) return
    let cancelled = false
    const timer = window.setTimeout(
      () => {
        void loadSnapshot(profileId, runId).then((snapshot) => {
          if (cancelled) return
          if (snapshot.run) setRunState(snapshot.run)
          if (snapshot.approvals) setApprovals(snapshot.approvals)
          setError(snapshot.error)
          setLoadNow(false)
          setTick((t) => t + 1)
        })
      },
      loadNow ? 0 : pollMs
    )
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [profileId, runId, pollMs, loadNow, inProgress, tick])

  const setRun = useCallback((next: Run): void => {
    setRunState(next)
    setError(null)
    if (next.status !== 'WAITING_FOR_APPROVAL') setApprovals([])
  }, [])
  const refresh = useCallback((): void => setLoadNow(true), [])

  return { run, setRun, approvals, error, refresh }
}
