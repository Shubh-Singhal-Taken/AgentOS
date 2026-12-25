/** Recent runs, shared by the Execution Workspace and the Orchestration View when no run is selected. */
import type { Profile, Run } from '../../../shared/api'
import { RunStatusPill } from '../components/status'
import { Callout } from '../components/ui'
import { api, isActive } from '../lib/api'
import { formatTime } from '../lib/format'
import { usePolled } from '../lib/usePolled'

const LIST_POLL_MS = 3000

interface RunListProps {
  profile: Profile
  openIn: 'workspace' | 'orchestration'
}

function progress(run: Run): string {
  if (run.steps.length === 0) return '—'
  const done = run.steps.filter((s) => s.status === 'succeeded').length
  return `${done} / ${run.steps.length}`
}

export function RunList({ profile, openIn }: RunListProps) {
  const runs = usePolled(
    () => api.listRuns(profile.profile_id, 30),
    `runs:${profile.profile_id}`,
    // A queued run starts by itself when a slot frees up, so the list keeps polling while one waits.
    (data) => (data?.some((run) => isActive(run) || run.status === 'QUEUED') ? LIST_POLL_MS : null)
  )

  if (runs.loading) {
    return (
      <div className="panel" aria-busy="true">
        <div className="panel-body">
          <div className="skeleton w80" />
          <div className="skeleton w60" />
        </div>
      </div>
    )
  }
  if (runs.error) {
    return (
      <Callout tone="danger" role="alert">
        {runs.error}
      </Callout>
    )
  }
  if (!runs.data || runs.data.length === 0) {
    return (
      <div className="panel empty">
        <b>No runs yet.</b>
        <span className="small muted">
          State a goal in the <a href="#command">Command Center</a>. Its plan and every step will appear here.
        </span>
      </div>
    )
  }
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th scope="col">Goal</th>
            <th scope="col">Status</th>
            <th scope="col">Steps done</th>
            <th scope="col">Created</th>
          </tr>
        </thead>
        <tbody>
          {runs.data.map((run) => (
            <tr key={run.run_id}>
              <td style={{ maxWidth: 520 }}>
                <a className="cell-link" href={`#${openIn}/${run.run_id}`}>
                  <span className="clamp-2">{run.goal_text}</span>
                </a>
              </td>
              <td>
                <RunStatusPill status={run.status} />
              </td>
              <td className="num">{progress(run)}</td>
              <td className="small muted num">{formatTime(run.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
