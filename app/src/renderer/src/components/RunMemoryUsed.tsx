/** The saved memory a run used. Content is shown only to the run's owner; a memory deleted since is marked forgotten. */
import type { RunMemoryUse, RunStatus } from '../../../shared/api'
import { api } from '../lib/api'
import { usePolled } from '../lib/usePolled'
import { Callout } from './ui'

function MemoryLine({ use }: { use: RunMemoryUse }) {
  let text = use.content
  if (use.forgotten) text = 'Forgotten: this memory has since been deleted.'
  else if (text === undefined) text = 'Hidden: only the person who ran this goal can see its content.'
  const missing = use.forgotten || use.content === undefined
  return (
    <li>
      <div className="row">
        <span className="chip chip-static">{use.type}</span>
        <span className={missing ? 'small muted' : 'small'}>{text}</span>
      </div>
    </li>
  )
}

interface RunMemoryUsedProps {
  profileId: string
  runId: string
  /** The list is loaded again whenever the run's status changes. */
  status: RunStatus
}

export function RunMemoryUsed({ profileId, runId, status }: RunMemoryUsedProps) {
  const memory = usePolled(
    () => api.runMemory(profileId, runId),
    `run-memory:${runId}:${status}`,
    () => null
  )
  if (memory.loading) return null
  return (
    <section className="stack" aria-labelledby="run-memory-title">
      <h2 id="run-memory-title" className="label">
        Memory used
      </h2>
      {memory.error && (
        <Callout tone="danger" role="alert">
          Could not load the memory this run used: {memory.error}
        </Callout>
      )}
      {!memory.error && (memory.data ?? []).length === 0 && (
        <span className="small muted">No saved memory was used for this run.</span>
      )}
      {(memory.data ?? []).length > 0 && (
        <ul className="report-list">
          {(memory.data ?? []).map((use) => (
            <MemoryLine key={use.item_id} use={use} />
          ))}
        </ul>
      )}
    </section>
  )
}
