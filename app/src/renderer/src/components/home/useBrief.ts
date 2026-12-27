/**
 * The profile's morning brief settings and its latest brief, with the two things Home can do with them: save the
 * settings, and prepare today's brief now. Preparing calls the AI model and can take up to a minute.
 */
import { useCallback, useEffect, useRef, useState, type RefObject } from 'react'
import type { BriefRecord, BriefState } from '../../../../shared/api'
import { api, describeError, errorMessage } from '../../lib/api'

/** How often a brief being prepared is checked, and how long "Prepare now" waits before leaving it to finish alone. */
export const PREPARING_POLL_MS = 2_000
const PREPARE_WAIT_MS = 180_000
const STILL_PREPARING =
  'The brief is still being prepared. It will appear in your conversations when it is ready.'

const sleep = (ms: number): Promise<void> => new Promise((resolve) => setTimeout(resolve, ms))

export type BriefBusy = 'saving' | 'preparing' | null

export interface BriefControl {
  brief: BriefState | null
  loadError: string | null
  busy: BriefBusy
  /** The last save or prepare that failed, in the backend's words. */
  actionError: string | null
  /** False once the card has gone (another conversation was opened): late results must not navigate. */
  alive: RefObject<boolean>
  reload: () => void
  save: (enabled: boolean, time: string) => Promise<boolean>
  /** The prepared brief, or null when it could not be prepared (actionError says why). */
  prepare: () => Promise<BriefRecord | null>
}

export function useBrief(profileId: string): BriefControl {
  const [brief, setBrief] = useState<BriefState | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [busy, setBusy] = useState<BriefBusy>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)
  const alive = useRef(true)

  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    setLoadError(null)
    api
      .brief(profileId)
      .then((result) => {
        if (cancelled) return
        if (result.ok && result.data) setBrief(result.data)
        else setLoadError(errorMessage(result, 'The morning brief could not be loaded.'))
      })
      .catch((error: unknown) => {
        if (!cancelled) setLoadError(describeError(error))
      })
    return () => {
      cancelled = true
    }
  }, [profileId, attempt])

  const reload = useCallback((): void => setAttempt((n) => n + 1), [])

  // A brief being prepared (by the schedule, or in another window) is checked again until it is final.
  const isPreparing = brief?.last?.outcome === 'preparing' && busy !== 'preparing'
  useEffect(() => {
    if (!isPreparing) return
    const timer = setTimeout(reload, PREPARING_POLL_MS)
    return () => clearTimeout(timer)
  }, [isPreparing, brief, reload])

  /** Waits for the record started at `at` to become final; null if it takes longer than PREPARE_WAIT_MS. */
  async function settled(at: string): Promise<BriefRecord | null> {
    const deadline = Date.now() + PREPARE_WAIT_MS
    while (Date.now() < deadline && alive.current) {
      await sleep(PREPARING_POLL_MS)
      const result = await api.brief(profileId)
      if (!result.ok || !result.data) throw new Error(errorMessage(result, 'The brief could not be checked.'))
      const last = result.data.last
      if (last && last.at === at && last.outcome !== 'preparing') {
        if (alive.current) setBrief(result.data)
        return last
      }
    }
    return null
  }

  async function save(enabled: boolean, time: string): Promise<boolean> {
    setBusy('saving')
    setActionError(null)
    try {
      const result = await api.saveBrief(profileId, enabled, time)
      if (!result.ok || !result.data) throw new Error(errorMessage(result, 'The brief settings were not saved.'))
      if (alive.current) setBrief(result.data)
      return true
    } catch (error: unknown) {
      if (alive.current) setActionError(describeError(error))
      return false
    } finally {
      if (alive.current) setBusy(null)
    }
  }

  async function prepare(): Promise<BriefRecord | null> {
    setBusy('preparing')
    setActionError(null)
    try {
      const result = await api.runBriefNow(profileId)
      if (!result.ok || !result.data) throw new Error(errorMessage(result, 'The brief could not be prepared.'))
      const started = result.data
      if (alive.current) setBrief((current) => (current ? { ...current, last: started } : current))
      if (started.outcome !== 'preparing') return started
      const record = await settled(started.at)
      if (!record && alive.current) setActionError(STILL_PREPARING)
      return record
    } catch (error: unknown) {
      if (alive.current) setActionError(describeError(error))
      return null
    } finally {
      if (alive.current) setBusy(null)
    }
  }

  return { brief, loadError, busy, actionError, alive, reload, save, prepare }
}
