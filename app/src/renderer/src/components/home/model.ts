/** Home conversation model: what the conversation shows, built from a thread's turns, and the small text helpers. */
import type { Run, RunStatus, Turn } from '../../../../shared/api'
import { runStatusLabel } from '../status'

/** The backend's limits for a turn and a thread title (backend/agentos/memory/threads.py). */
export const MAX_TURN_CHARS = 4000
const TITLE_CHARS = 80
/** A goal typed in the composer; the same limit as the Command Center and the overlay. */
export const GOAL_LIMIT = 2000
/** How often a run is checked while it is in progress. */
export const RUN_POLL_MS = 2000

/** A goal the person sent. When `live`, its run is followed in place (plan, progress, approvals, result). */
export interface UserEntry {
  kind: 'user'
  key: string
  text: string
  runId: string | null
  /** The thread already had earlier turns, so the planner was given them as context. */
  usedContext: boolean
  live: boolean
  /** The run as the backend returned it on submit; null when the run is loaded later (an earlier conversation). */
  initialRun: Run | null
}

/** A recorded agent reply: the outcome of a finished run, as saved in the thread. */
export interface AgentEntry {
  kind: 'agent'
  key: string
  text: string
  runId: string | null
}

/** A goal on its way to the planner. */
export interface PendingEntry {
  kind: 'pending'
  key: string
  text: string
  usedContext: boolean
}

export type Entry = UserEntry | AgentEntry | PendingEntry

/** Statuses during which a run is checked again every RUN_POLL_MS. */
export const POLLED_STATUSES: ReadonlySet<RunStatus> = new Set([
  'CREATED',
  'PLANNING',
  'QUEUED',
  'RUNNING',
  'WAITING_FOR_APPROVAL',
  'RETRYING'
])

/**
 * The conversation as shown, oldest first. A user turn whose run already has a recorded agent reply is history: the
 * reply follows it. A user turn without one is still live (its plan may be waiting, or its run may still be going), so
 * it is followed in place and records its reply once the run ends.
 */
export function entriesFromTurns(turns: ReadonlyArray<Turn>): Entry[] {
  const ordered = [...turns].sort((a, b) => a.seq - b.seq)
  const asked = new Set(ordered.filter((t) => t.role === 'user' && t.run_id).map((t) => t.run_id))
  // A reply is shown right under the goal it answers, even when a later goal was sent before that run finished.
  const replyTo = new Map(
    ordered.filter((t) => t.role === 'agent' && t.run_id && asked.has(t.run_id)).map((t) => [t.run_id, t] as const)
  )
  const entries: Entry[] = []
  ordered.forEach((turn, index) => {
    if (turn.role === 'agent') {
      if (!turn.run_id || !replyTo.has(turn.run_id)) entries.push(agentEntry(turn))
      return
    }
    const reply = turn.run_id ? replyTo.get(turn.run_id) : undefined
    entries.push({
      kind: 'user',
      key: turn.turn_id,
      text: turn.content,
      runId: turn.run_id,
      usedContext: index > 0,
      live: turn.run_id !== null && !reply,
      initialRun: null
    })
    if (reply) entries.push(agentEntry(reply))
  })
  return entries
}

function agentEntry(turn: Turn): AgentEntry {
  return { kind: 'agent', key: turn.turn_id, text: turn.content, runId: turn.run_id }
}

/** The agent turn recorded when a run ends: its status and what happened, in plain text. */
export function outcomeText(run: Run): string {
  const label = runStatusLabel(run.status)
  const detail = run.final_report?.headline ?? run.summary ?? run.errors[0] ?? ''
  const text = detail.trim() ? `${label}: ${detail.trim()}` : label
  return text.slice(0, MAX_TURN_CHARS)
}

/** A conversation's title in the list: the start of its first goal, on one line. */
export function titleFrom(goal: string): string {
  const line = goal.replace(/\s+/g, ' ').trim()
  return line.length > TITLE_CHARS ? `${line.slice(0, TITLE_CHARS - 1)}…` : line
}

/** "Good morning", "Good afternoon" or "Good evening" for the given hour (0 to 23). */
export function partOfDay(hour: number): string {
  if (hour >= 5 && hour < 12) return 'Good morning'
  if (hour >= 12 && hour < 17) return 'Good afternoon'
  return 'Good evening'
}

/** The first word of a display name ("Ada Admin" becomes "Ada"). */
export function firstName(displayName: string): string {
  return displayName.trim().split(/\s+/)[0] ?? ''
}
