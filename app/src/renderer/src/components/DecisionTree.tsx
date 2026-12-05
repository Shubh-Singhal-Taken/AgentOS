/**
 * One run's decisions as a tree, built only from its audit events: the goal, the checked plan, then every step with
 * what happened to it (started, approval asked and decided, finished and how it was verified), in order.
 */
import type { AuditEvent, Profile, RiskTier } from '../../../shared/api'
import { actorName, eventDetail, eventLabel, stepOf } from '../lib/auditText'
import { formatTime } from '../lib/format'
import { RiskBadge } from './ui'

interface PlannedStep {
  key: string
  agent: string
  tool: string | null
  risk_tier: RiskTier
}

function plannedSteps(event: AuditEvent | undefined): PlannedStep[] {
  const steps = event?.payload.steps
  return Array.isArray(steps) ? (steps as PlannedStep[]) : []
}

function Node({ event, profiles }: { event: AuditEvent; profiles: Profile[] }) {
  const detail = eventDetail(event)
  return (
    <div className="tree-node">
      <span className="small muted num">{formatTime(event.ts)}</span>
      <b>{eventLabel(event.event_type)}</b>
      <span className="small muted">by {actorName(event.actor, profiles)}</span>
      {detail && <span className="small tree-detail">{detail}</span>}
    </div>
  )
}

export function DecisionTree({ events, profiles }: { events: AuditEvent[]; profiles: Profile[] }) {
  const byStep = new Map<string, AuditEvent[]>()
  const runLevel: AuditEvent[] = []
  for (const event of events) {
    const step = stepOf(event)
    if (step) byStep.set(step, [...(byStep.get(step) ?? []), event])
    else runLevel.push(event)
  }
  const lastPlan = [...runLevel].reverse().find((e) => e.event_type === 'plan.validated')
  const planned = plannedSteps(lastPlan)
  const keys = [...new Set([...planned.map((s) => s.key), ...byStep.keys()])]

  if (events.length === 0) return <p className="small muted">No events for this run yet.</p>
  return (
    <ol className="tree" aria-label="Decision tree">
      {runLevel.map((event) => (
        <li key={event.event_id}>
          <Node event={event} profiles={profiles} />
          {event === lastPlan && keys.length > 0 && (
            <ol className="tree">
              {keys.map((key) => {
                const spec = planned.find((s) => s.key === key)
                const happened = byStep.get(key) ?? []
                return (
                  <li key={key}>
                    <div className="tree-node">
                      <b className="mono">{key}</b>
                      <span className="mono small">{spec?.tool ?? 'writing step (AI model)'}</span>
                      {spec && <RiskBadge tier={spec.risk_tier} />}
                    </div>
                    {happened.length === 0 ? (
                      <span className="small muted">Never ran.</span>
                    ) : (
                      <ol className="tree">
                        {happened.map((item) => (
                          <li key={item.event_id}>
                            <Node event={item} profiles={profiles} />
                          </li>
                        ))}
                      </ol>
                    )}
                  </li>
                )
              })}
            </ol>
          )}
        </li>
      ))}
    </ol>
  )
}
