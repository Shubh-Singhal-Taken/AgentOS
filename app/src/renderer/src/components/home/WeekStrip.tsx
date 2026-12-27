/**
 * One quiet line about the last seven days: tasks, verified steps, approvals, and the time saved. The minutes are an
 * estimate from per-step guesses, never a measurement, so they are always labelled that way and the method is a tap away.
 */
import type { WeekStats } from '../../../../shared/api'
import { api } from '../../lib/api'
import { usePolled } from '../../lib/usePolled'

function count(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`
}

export function weekParts(stats: WeekStats): string[] {
  return [
    count(stats.runs.total, 'task', 'tasks'),
    count(stats.steps_automated, 'step automated', 'steps automated'),
    count(stats.approvals_given, 'approval', 'approvals')
  ]
}

export function WeekStrip({ profileId }: { profileId: string }) {
  const week = usePolled(() => api.weekStats(profileId), `home-week:${profileId}`, () => null)
  if (week.error) {
    return <p className="home-week small muted">This week’s summary could not be loaded: {week.error}</p>
  }
  const stats = week.data
  if (!stats || stats.runs.total === 0) return null

  return (
    <div className="home-week">
      <p className="small muted">
        <span className="home-week-lead">This week:</span> {weekParts(stats).join(' · ')} ·{' '}
        <span className="num" title={stats.method}>
          ≈ {stats.estimated_minutes_saved} min saved (estimate)
        </span>
      </p>
      <details className="home-week-method small">
        <summary>How is this worked out?</summary>
        <p className="muted">{stats.method}</p>
      </details>
    </div>
  )
}
