/** Pieces shared by the Memory screen and its panels: the item types, their labels and where an item came from. */
import type { MemoryType } from '../../../shared/api'
import { shortId } from '../lib/format'

export const MEMORY_TYPES: ReadonlyArray<{ type: MemoryType; label: string; hint: string }> = [
  { type: 'preference', label: 'Preference', hint: 'How things should be done, for example "Alex prefers mornings".' },
  { type: 'project', label: 'Project', hint: 'Facts about a project: dates, owners, decisions.' },
  { type: 'team', label: 'Team', hint: 'Who is who: roles, addresses, channels.' },
  { type: 'episode', label: 'History', hint: 'What happened in a past run.' },
  { type: 'feedback', label: 'Feedback', hint: 'What went well or badly in a run.' }
]

export const TYPE_LABEL = Object.fromEntries(MEMORY_TYPES.map((t) => [t.type, t.label])) as Record<MemoryType, string>

const RUN_ID = /^[0-9a-f]{32}$/

/** Where an item came from: added by hand, saved by an agent during a run, or taken from feedback on a run. */
export function MemorySource({ source }: { source: string | null }) {
  const [kind = '', runId = ''] = (source ?? '').split(':')
  if ((kind === 'run' || kind === 'feedback') && RUN_ID.test(runId)) {
    return (
      <a className="cell-link small" href={`#workspace/${runId}`}>
        {kind === 'run' ? `Saved by an agent in run ${shortId(runId)}` : `Your feedback on run ${shortId(runId)}`}
      </a>
    )
  }
  return <span className="small muted">Added by you</span>
}
