/**
 * The morning brief, as Home shows it: today's local date, which state the brief card is in, and the short text a
 * notification carries. The backend decides everything (when it runs, whether it starts by itself); this only reads.
 */
import type { BriefRecord, BriefState } from '../../../../shared/api'

/** The backend's default brief time, used before the person picks one. */
export const DEFAULT_BRIEF_TIME = '08:30'

/** A date as the backend writes a brief's `date`: local YYYY-MM-DD. */
export function localDate(now: Date): string {
  const pad = (n: number): string => String(n).padStart(2, '0')
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
}

export type BriefView =
  | { kind: 'off'; time: string }
  | { kind: 'waiting'; time: string }
  | { kind: 'today'; time: string; record: BriefRecord }

export function briefView(brief: BriefState, now: Date): BriefView {
  if (!brief.enabled) return { kind: 'off', time: brief.time || DEFAULT_BRIEF_TIME }
  const last = brief.last
  if (last && last.date === localDate(now)) return { kind: 'today', time: brief.time, record: last }
  return { kind: 'waiting', time: brief.time }
}

/** The card's headline and the line under it for a brief prepared today. */
export function outcomeText(record: BriefRecord): { title: string; detail: string } {
  switch (record.outcome) {
    case 'preparing':
      return { title: 'Preparing your brief…', detail: 'AgentOS is planning it now. This can take a minute.' }
    case 'auto_ran':
      return { title: 'Your morning brief is ready', detail: 'Every step only reads, so it started by itself.' }
    case 'needs_review':
      return { title: 'Your brief needs a look', detail: record.note || 'Nothing has run yet.' }
    case 'failed':
      return { title: 'Today’s brief couldn’t be prepared', detail: record.note }
  }
}

/** The notification title: the card's headline, so a brief that failed never says it is ready. */
export function notifyTitle(record: BriefRecord): string {
  return `${outcomeText(record).title} · AgentOS`
}

/** The notification body for a brief prepared on schedule. */
export function notifyText(record: BriefRecord): string {
  switch (record.outcome) {
    case 'preparing':
      return 'AgentOS is preparing it now.'
    case 'auto_ran':
      return 'It started by itself because every step only reads. Open AgentOS to see it.'
    case 'needs_review':
      return record.note ? `Nothing has run yet: ${record.note}` : 'Nothing has run yet. Open AgentOS to look at it.'
    case 'failed':
      return record.note ? `It couldn’t be prepared: ${record.note}` : 'It couldn’t be prepared.'
  }
}
