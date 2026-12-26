/**
 * The Home conversation: which thread is open (its ID is kept in the URL as #home/<thread id>), its entries, sending a
 * goal inside it, and recording each finished run as one agent turn so the conversation memory includes the result.
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import type { Profile, Run } from '../../../../shared/api'
import { api, describeError, errorMessage } from '../../lib/api'
import { navigate } from '../Shell'
import { entriesFromTurns, outcomeText, titleFrom, type Entry, type UserEntry } from './model'

/** `stale`: the person opened another conversation before the send failed, so the failure is not about the open one. */
export type SendResult = { ok: true } | { ok: false; error: string; stale: boolean }

export interface Conversation {
  threadId: string | null
  entries: Entry[]
  loading: boolean
  loadError: string | null
  sending: boolean
  send: (text: string) => Promise<SendResult>
  /** Record a finished run as an agent turn in `threadId`, once. Returns an error message, or null. */
  recordOutcome: (threadId: string, run: Run) => Promise<string | null>
  retryLoad: () => void
}

interface ThreadState {
  threadId: string | null
  entries: Entry[]
  loading: boolean
  loadError: string | null
}

const EMPTY: ThreadState = { threadId: null, entries: [], loading: false, loadError: null }

/** Runs whose outcome is being recorded right now, across Home instances (leaving and coming back mid-request). */
const RECORDING = new Set<string>()

/** Load the thread the URL names; nothing to load for a new conversation. */
function useThreadState(profileId: string, threadId: string | null) {
  const [state, setState] = useState<ThreadState>(EMPTY)
  const [attempt, setAttempt] = useState(0)
  /** A thread this screen created and already holds: the URL catching up with it must not reload it. */
  const held = useRef<string | null>(null)
  /** The thread the shown entries belong to, read by async work that outlives a render. */
  const current = useRef<string | null>(null)
  /** Changes whenever the open conversation changes or Home goes away: async work started before must not adopt a
   * thread or navigate after that. */
  const generation = useRef(0)
  const bump = (): void => {
    generation.current += 1
  }

  useEffect(() => {
    if (threadId !== null && threadId === held.current) return bump
    held.current = null
    current.current = threadId
    if (threadId === null) {
      setState(EMPTY)
      return bump
    }
    let cancelled = false
    setState({ threadId, entries: [], loading: true, loadError: null })
    api
      .getThread(profileId, threadId)
      .then((result) => {
        if (cancelled) return
        if (result.ok && result.data) {
          setState({ threadId, entries: entriesFromTurns(result.data.turns), loading: false, loadError: null })
        } else {
          setState({ threadId, entries: [], loading: false, loadError: errorMessage(result, 'This conversation could not be loaded.') })
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) setState({ threadId, entries: [], loading: false, loadError: describeError(error) })
      })
    return () => {
      cancelled = true
      bump()
    }
  }, [profileId, threadId, attempt])

  const retryLoad = useCallback((): void => setAttempt((n) => n + 1), [])
  return { state, setState, held, current, generation, retryLoad }
}

/** Put a sent goal where its pending placeholder is. If the conversation was reloaded meanwhile (left and reopened),
 * the placeholder is gone: add the goal at the end unless the reload already shows its run. */
function placeEntry(entries: Entry[], entry: UserEntry): Entry[] {
  if (entries.some((e) => e.key === entry.key)) return entries.map((e) => (e.key === entry.key ? entry : e))
  if (entries.some((e) => e.kind === 'user' && e.runId === entry.runId)) return entries
  return [...entries, entry]
}

export function useConversation(profile: Profile, threadId: string | null): Conversation {
  const profileId = profile.profile_id
  const { state, setState, held, current, generation, retryLoad } = useThreadState(profileId, threadId)
  const [sending, setSending] = useState(false)
  const recorded = useRef<Set<string>>(new Set())

  /** The open thread, or a new one. A new thread becomes the open conversation (and the URL) only if the person is
   * still on this new conversation when it is created; the goal is sent to it either way. */
  async function ensureThread(firstGoal: string): Promise<string> {
    if (current.current) return current.current
    const startedIn = generation.current
    const created = await api.createThread(profileId, 'home', titleFrom(firstGoal))
    if (!created.ok || !created.data) throw new Error(errorMessage(created, 'Could not start a conversation.'))
    const id = created.data.thread_id
    if (generation.current !== startedIn) return id
    held.current = id
    current.current = id
    setState((s) => ({ ...s, threadId: id }))
    navigate('home', id)
    return id
  }

  async function send(text: string): Promise<SendResult> {
    const key = `goal-${Date.now()}`
    const usedContext = state.entries.length > 0
    let target = current.current
    setSending(true)
    setState((s) => ({ ...s, entries: [...s.entries, { kind: 'pending', key, text, usedContext }] }))
    try {
      const id = await ensureThread(text)
      target = id
      const result = await api.submitGoalInThread(profileId, id, text)
      if (!result.ok || !result.data) throw new Error(errorMessage(result, 'The plan could not be created.'))
      const run = result.data
      const entry: UserEntry = { kind: 'user', key, text, runId: run.run_id, usedContext, live: true, initialRun: run }
      if (current.current === id) setState((s) => ({ ...s, entries: placeEntry(s.entries, entry) }))
      return { ok: true }
    } catch (error: unknown) {
      setState((s) => ({ ...s, entries: s.entries.filter((e) => e.key !== key) }))
      return { ok: false, error: describeError(error), stale: current.current !== target }
    } finally {
      setSending(false)
    }
  }

  // Recorded once: a run ID is claimed before any request, and the thread is checked for an existing reply first (it
  // may have been recorded by an earlier visit or another window).
  const recordOutcome = useCallback(
    async (inThread: string, run: Run): Promise<string | null> => {
      if (profile.role === 'auditor' || recorded.current.has(run.run_id) || RECORDING.has(run.run_id)) return null
      recorded.current.add(run.run_id)
      RECORDING.add(run.run_id)
      try {
        const detail = await api.getThread(profileId, inThread)
        if (!detail.ok || !detail.data) throw new Error(errorMessage(detail, 'Could not check the conversation.'))
        if (detail.data.turns.some((t) => t.role === 'agent' && t.run_id === run.run_id)) return null
        const added = await api.addTurn(profileId, inThread, { role: 'agent', content: outcomeText(run), run_id: run.run_id })
        if (!added.ok) throw new Error(errorMessage(added, 'The result was not saved to the conversation.'))
        return null
      } catch (error: unknown) {
        recorded.current.delete(run.run_id)
        return describeError(error)
      } finally {
        RECORDING.delete(run.run_id)
      }
    },
    [profile.role, profileId]
  )

  return {
    threadId: state.threadId,
    entries: state.entries,
    loading: state.loading,
    loadError: state.loadError,
    sending,
    send,
    recordOutcome,
    retryLoad
  }
}
