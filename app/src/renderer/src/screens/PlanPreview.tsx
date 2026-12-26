/** Plan preview: every step, its agent, tool, risk tier and dependencies, shown before anything can run. */
import { useId } from 'react'
import type { Run } from '../../../shared/api'
import { AgentChip, Callout, Icon, RiskBadge, joinKeys } from '../components/ui'

interface PlanPreviewProps {
  run: Run
  canRun: boolean
  starting: boolean
  startError: string | null
  onRun: () => void
  onDiscard: () => void
}

export function PlanPreview({ run, canRun, starting, startError, onRun, onDiscard }: PlanPreviewProps) {
  const missing = run.missing_connectors
  const approvals = run.steps.filter((s) => s.requires_approval).map((s) => s.key)
  const parallel = run.steps.filter((s) => s.depends_on.length === 0).map((s) => s.key)
  // Unique per preview: Home can show several plans in one conversation.
  const titleId = useId()

  return (
    <section className="stack plan" aria-labelledby={titleId}>
      {run.clarifications.length > 0 && (
        <div className="stack">
          <span className="label">You told AgentOS</span>
          <div className="row">
            {run.clarifications.map((c) => (
              <span className="chip" key={c.question}>
                <b>{c.question}</b> {c.answer}
              </span>
            ))}
          </div>
        </div>
      )}
      <div className="row">
        <h2 id={titleId} className="plan-title">
          Plan · {run.steps.length} {run.steps.length === 1 ? 'step' : 'steps'}
        </h2>
        {approvals.length > 0 && (
          <span className="pill st-awaiting">
            <Icon name="clock" />
            {approvals.length} {approvals.length === 1 ? 'approval' : 'approvals'} needed
          </span>
        )}
        <span className="small muted mono">{run.run_id.slice(0, 8)}</span>
      </div>
      {run.summary && <p style={{ margin: 0 }}>{run.summary}</p>}
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th scope="col">Step</th>
              <th scope="col">Agent</th>
              <th scope="col">What it will do</th>
              <th scope="col">Risk</th>
              <th scope="col">Runs</th>
            </tr>
          </thead>
          <tbody>
            {run.steps.map((step) => (
              <tr key={step.key} className={step.risk_tier === 'high_impact' ? 'hi' : undefined}>
                <td className="mono">{step.key}</td>
                <td>
                  <AgentChip agent={step.agent} />
                </td>
                <td>
                  {step.title}
                  <div className="small muted mono">{step.tool ?? 'Reasoning step (no tool)'}</div>
                </td>
                <td>
                  <RiskBadge tier={step.risk_tier} />
                </td>
                <td className="small muted">{step.depends_on.length ? `after ${step.depends_on.join(', ')}` : 'first'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="small" style={{ margin: 0 }}>
        {parallel.length > 1 && <>{joinKeys(parallel)} can run at the same time. </>}
        {approvals.length > 0 ? (
          <b>Nothing is sent, posted or deleted until you approve {joinKeys(approvals)}.</b>
        ) : (
          <b>This plan only reads and drafts; nothing is sent.</b>
        )}
      </p>
      {missing.length > 0 && (
        <Callout tone="warn">
          <b>Connect {missing.join(', ')} to run this plan.</b>
          <span className="small">
            Open <a href="#integrations">Integrations</a>, connect the app, then run the plan from the{' '}
            <a href={`#workspace/${run.run_id}`}>Execution Workspace</a>.
          </span>
        </Callout>
      )}
      {startError && (
        <Callout tone="danger" role="alert">
          {startError}
        </Callout>
      )}
      <div className="row plan-actions">
        <button className="btn" type="button" disabled={starting} onClick={onDiscard}>
          Discard plan
        </button>
        {canRun && (
          <button
            className="btn btn-primary"
            type="button"
            disabled={starting || missing.length > 0}
            onClick={onRun}
          >
            {starting ? 'Starting…' : 'Run plan'}
          </button>
        )}
      </div>
    </section>
  )
}
