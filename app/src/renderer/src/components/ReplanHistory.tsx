/** Automatic replanning of one run: each attempt, the step that triggered it, what it replaced and how it ended. The
 * replaced steps stay in the step list, marked, so the history is never hidden. */
import type { PlanStep, Replan } from '../../../shared/api'
import { formatTime } from '../lib/format'
import { joinKeys } from './ui'

const REPLAN_STATUS: Record<string, string> = {
  running: 'Working on a new plan',
  accepted: 'New steps added',
  completed: 'Completed',
  failed: 'Failed',
  validation_failed: 'New plan rejected by safety checks',
  cancelled: 'Cancelled'
}

function statusLabel(status: string): string {
  return REPLAN_STATUS[status] ?? status.replace(/_/g, ' ')
}

/** "Replaced by replan 1" for an original step a replan replaced, "Added by replan 1" for a replacement step. */
export function replanMark(step: PlanStep, replans: Replan[]): string | null {
  const attemptOf = (id: string): string => {
    const replan = replans.find((r) => r.attempt_id === id)
    return replan ? ` ${replan.attempt}` : ''
  }
  if (step.superseded_by) return `Replaced by replan${attemptOf(step.superseded_by)}`
  if (step.replan_id) return `Added by replan${attemptOf(step.replan_id)}`
  return null
}

function ReplanItem({ replan }: { replan: Replan }) {
  return (
    <li>
      <div className="row">
        <b>Replan {replan.attempt}</b>
        <span className="small">
          after step <span className="mono">{replan.trigger_step_key}</span>
        </span>
        <span className="chip chip-static">{statusLabel(replan.status)}</span>
        <span className="small muted num">{formatTime(replan.created_at)}</span>
      </div>
      {replan.reason && <p className="small" style={{ margin: 0 }}>{replan.reason}</p>}
      {replan.affected_keys.length > 0 && (
        <span className="small muted">
          Replaced steps: <span className="mono">{joinKeys(replan.affected_keys)}</span>
        </span>
      )}
      <span className="small muted">
        {replan.replacement_keys.length > 0 ? (
          <>
            New steps: <span className="mono">{joinKeys(replan.replacement_keys)}</span>
          </>
        ) : (
          'No new steps were added.'
        )}
      </span>
      {replan.error && <span className="small step-error">{replan.error.message}</span>}
    </li>
  )
}

export function ReplanHistory({ replans }: { replans: Replan[] }) {
  if (replans.length === 0) return null
  const ordered = [...replans].sort((a, b) => a.attempt - b.attempt)
  return (
    <section className="stack" aria-labelledby="replans-title">
      <h2 id="replans-title" className="label">
        Replan history
      </h2>
      <p className="small muted" style={{ margin: 0 }}>
        When a step failed, AgentOS planned replacement steps. Replaced steps stay in the list below, marked.
      </p>
      <ol className="report-list">
        {ordered.map((replan) => (
          <ReplanItem key={replan.attempt_id} replan={replan} />
        ))}
      </ol>
    </section>
  )
}
