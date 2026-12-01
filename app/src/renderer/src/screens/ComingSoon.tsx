/** Placeholder for screens built later in the plan. States plainly that nothing works here yet. */
import type { RouteId } from '../components/Shell'
import { NAV } from '../components/Shell'

export type PlannedRoute = Exclude<RouteId, 'command' | 'workspace' | 'orchestration' | 'approvals' | 'integrations'>

const PLANNED: Record<PlannedRoute, { day: number; what: string }> = {
  dashboard: { day: 4, what: 'Active runs, pending approvals, recent activity, recommendations and integration health.' },
  memory: { day: 4, what: 'Your saved preferences, project and team facts, and run history: search, edit and delete.' },
  audit: { day: 4, what: 'The tamper-evident log of every decision and action, with Verify chain.' },
  settings: { day: 4, what: 'Profiles and roles, risk policy, file access scope and the AI model.' }
}

export function ComingSoon({ route }: { route: PlannedRoute }) {
  const label = NAV.find((item) => item.id === route)?.label ?? route
  const { day, what } = PLANNED[route]
  return (
    <>
      <div className="screen-head">
        <h1 className="screen-title">{label}</h1>
      </div>
      <div className="panel">
        <div className="empty">
          <span className="pill st-pending">Built on Day {day}</span>
          <p style={{ margin: 0 }}>{what}</p>
          <p className="small muted" style={{ margin: 0 }}>
            This screen is not built yet, so it shows no data. Start from the Command Center.
          </p>
          <a className="btn" href="#command">
            Open Command Center
          </a>
        </div>
      </div>
    </>
  )
}
