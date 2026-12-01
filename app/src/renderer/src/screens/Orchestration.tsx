/** Agent Activity & Orchestration View (SCR-04): the plan as a live dependency graph, plus per-agent activity. */
import type { AgentName, PlanStep, Profile, RiskTier, Run } from '../../../shared/api'
import { RunStatusPill, StepStatusPill, stepLabel, stepTone } from '../components/status'
import { AGENTS, AgentChip, Callout, Icon, joinKeys } from '../components/ui'
import { api, isActive } from '../lib/api'
import { NODE_H, NODE_W, edgePath, layoutDag, type DagNode } from '../lib/dag'
import { usePolled } from '../lib/usePolled'
import { RunList } from './RunList'

const ACTIVE_POLL_MS = 750
const RETRY_MS = 3000
const TITLE_CHARS = 25
const MIN_GRAPH_PX = 960 // below this the graph scrolls instead of shrinking, so its text stays readable
const RISK_LABEL: Record<RiskTier, string> = {
  read: 'read',
  write: 'write',
  high_impact: 'high-impact, needs approval',
  blocked: 'blocked'
}

interface OrchestrationProps {
  profile: Profile
  runId: string | null
}

export function Orchestration({ profile, runId }: OrchestrationProps) {
  if (runId) return <GraphForRun key={runId} profile={profile} runId={runId} />
  return (
    <>
      <div className="screen-head">
        <div>
          <h1 className="screen-title">Orchestration</h1>
          <p className="screen-sub" style={{ margin: 0 }}>
            How the Supervisor split a goal across agents, and what ran in parallel. Pick a run.
          </p>
        </div>
      </div>
      <RunList profile={profile} openIn="orchestration" />
    </>
  )
}

function GraphForRun({ profile, runId }: { profile: Profile; runId: string }) {
  const run = usePolled(
    () => api.getRun(profile.profile_id, runId),
    `graph:${runId}`,
    (data) => (data === null ? RETRY_MS : isActive(data) ? ACTIVE_POLL_MS : null)
  )
  if (run.loading) {
    return (
      <div className="panel" aria-busy="true">
        <div className="panel-body">
          <div className="skeleton w80" />
        </div>
      </div>
    )
  }
  if (!run.data) {
    return (
      <Callout tone="danger" role="alert">
        {run.error ?? 'This run could not be loaded.'} <a href="#orchestration">Back to all runs</a>
      </Callout>
    )
  }
  return <GraphView run={run.data} />
}

function truncate(text: string, max: number): string {
  return text.length <= max ? text : `${text.slice(0, max - 1)}…`
}

function Node({ node, runId }: { node: DagNode; runId: string }) {
  if (!node.step) {
    return (
      <g transform={`translate(${node.x},${node.y})`} className="dag-node dag-supervisor">
        <rect width={NODE_W} height={NODE_H} rx={10} />
        <text x={14} y={27} className="dag-title">
          Supervisor
        </text>
        <text x={14} y={47} className="dag-meta">
          plans · dispatches agents
        </text>
      </g>
    )
  }
  const step = node.step
  const label = `${step.key} ${step.title}. ${AGENTS[step.agent].name} agent. ${stepLabel(step.status)}.`
  return (
    <a href={`#workspace/${runId}`} aria-label={label}>
      <g transform={`translate(${node.x},${node.y})`} className={`dag-node tone-${stepTone(step.status)}`}>
        <title>{`${step.key} · ${step.title}\n${step.tool ?? 'reasoning step'} · ${RISK_LABEL[step.risk_tier]} · ${stepLabel(step.status)}`}</title>
        <rect width={NODE_W} height={NODE_H} rx={10} />
        <rect width={4} height={NODE_H - 16} x={0} y={8} rx={2} className="dag-bar" />
        <text x={14} y={26} className="dag-title">
          <tspan className="dag-key">{step.key}</tspan> {truncate(step.title, TITLE_CHARS)}
        </text>
        <text x={14} y={47} className="dag-meta">
          {AGENTS[step.agent].name} · {stepLabel(step.status)}
        </text>
      </g>
    </a>
  )
}

function AgentActivity({ steps }: { steps: PlanStep[] }) {
  const byAgent = new Map<AgentName, PlanStep[]>()
  for (const step of steps) byAgent.set(step.agent, [...(byAgent.get(step.agent) ?? []), step])
  return (
    <section className="panel" aria-labelledby="agents-title">
      <div className="panel-body">
        <h2 id="agents-title" className="label">
          Agent activity
        </h2>
        <ul className="agent-lanes">
          {[...byAgent.entries()].map(([agent, agentSteps]) => (
            <li key={agent}>
              <AgentChip agent={agent} />
              <div className="row">
                {agentSteps.map((step) => (
                  <span key={step.key} className="row" style={{ gap: 4 }}>
                    <span className="mono small">{step.key}</span>
                    <StepStatusPill status={step.status} />
                  </span>
                ))}
              </div>
            </li>
          ))}
        </ul>
      </div>
    </section>
  )
}

function GraphView({ run }: { run: Run }) {
  const layout = layoutDag(run.steps)
  const parallelWaves = layout.waves.filter((wave) => wave.length > 1)
  return (
    <>
      <div className="stack" style={{ gap: 12 }}>
        <a className="small back-link" href="#orchestration">
          ← All runs
        </a>
        <div className="screen-head">
          <div className="stack" style={{ gap: 6, minWidth: 0, flex: 1 }}>
            <div className="row">
              <RunStatusPill status={run.status} />
              <span className="small muted">
                {run.steps.length} steps · {layout.waves.length} {layout.waves.length === 1 ? 'wave' : 'waves'}
              </span>
            </div>
            <h1 className="screen-title run-goal">{run.goal_text}</h1>
          </div>
          <a className="btn" href={`#workspace/${run.run_id}`}>
            <Icon name="runs" />
            Timeline view
          </a>
        </div>
      </div>
      {run.steps.length === 0 ? (
        <div className="panel empty">This run has no plan steps.</div>
      ) : (
        <div className="dag-wrap">
          <svg
            className="dag"
            viewBox={`0 0 ${layout.width} ${layout.height}`}
            style={{ width: '100%', height: 'auto', maxWidth: layout.width, minWidth: Math.min(layout.width, MIN_GRAPH_PX) }}
            role="group"
            aria-label="Plan graph: the Supervisor on the left, each column a wave of steps that run in parallel"
          >
            <defs>
              <marker id="dag-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto">
                <path d="M0,0 L10,5 L0,10 z" className="dag-arrowhead" />
              </marker>
            </defs>
            {layout.edges.map((edge) => (
              <path
                key={`${edge.from.key}-${edge.to.key}`}
                d={edgePath(edge)}
                className={`dag-edge${edge.fromSupervisor ? ' dag-edge-dispatch' : ''}${
                  edge.from.step?.status === 'succeeded' ? ' dag-edge-done' : ''
                }`}
                markerEnd="url(#dag-arrow)"
              />
            ))}
            {layout.nodes.map((node) => (
              <Node key={node.key} node={node} runId={run.run_id} />
            ))}
          </svg>
        </div>
      )}
      {parallelWaves.length > 0 && (
        <p className="small muted" style={{ margin: 0 }}>
          {parallelWaves.map((wave) => joinKeys(wave)).join('; ')} can run at the same time.
        </p>
      )}
      {run.steps.length > 0 && <AgentActivity steps={run.steps} />}
    </>
  )
}
