/** Placeholder for screens built later in the plan. States plainly that nothing works here yet. */
import type { RouteId } from '../components/Shell'
import { NAV } from '../components/Shell'

export type PlannedRoute = Exclude<
  RouteId,
  'home' | 'command' | 'workspace' | 'orchestration' | 'approvals' | 'integrations' | 'settings' | 'audit' | 'memory' | 'dashboard'
>

const PLANNED: Record<PlannedRoute, { day: number; what: string }> = {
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
