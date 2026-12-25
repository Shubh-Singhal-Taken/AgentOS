/** Execution Workspace (SCR-03): live timeline of one run's steps, their outputs, the final report, and cancel. */
import { useState } from 'react'
import type { PlanStep, Profile, Run, RunStatus, StepStatus } from '../../../shared/api'
import { DELETABLE, DeleteRun } from '../components/DeleteRun'
import { FinalReportPanel } from '../components/FinalReport'
import { ReplanHistory, replanMark } from '../components/ReplanHistory'
import { RunFeedback } from '../components/RunFeedback'
import { RunMemoryUsed } from '../components/RunMemoryUsed'
import { QueuedNotice, RunLimitNotice, RunResourcesPanel } from '../components/RunResources'
import { navigate } from '../components/Shell'
import { NoticeView, useAction } from '../components/useAction'
import { RunStatusPill, StepStatusPill, stepLabel, stepTone } from '../components/status'
import { AgentChip, Callout, Icon, RiskBadge } from '../components/ui'
import { api, describeError, errorMessage, isActive } from '../lib/api'
import { formatDuration, formatTime, shortId } from '../lib/format'
import { usePolled } from '../lib/usePolled'
import { RunList } from './RunList'

const ACTIVE_POLL_MS = 750
const QUEUED_POLL_MS = 2000
const RETRY_MS = 3000
const MAX_OUTPUT_CHARS = 8000
const CANCELLABLE: ReadonlySet<RunStatus> = new Set([
  'CLARIFYING',
  'PLAN_READY',
  'QUEUED',
  'RUNNING',
  'WAITING_FOR_APPROVAL',
  'RETRYING'
])
const ENDED_BADLY: ReadonlySet<StepStatus> = new Set(['failed', 'skipped', 'rejected', 'expired', 'cancelled'])

interface WorkspaceProps {
  profile: Profile
  runId: string | null
}

export function Workspace({ profile, runId }: WorkspaceProps) {
  if (runId) return <RunDetail key={runId} profile={profile} runId={runId} />
  return (
    <>
      <div className="screen-head">
        <div>
          <h1 className="screen-title">Execution Workspace</h1>
          <p className="screen-sub" style={{ margin: 0 }}>
            Every run, step by step. Open one to follow it live.
          </p>
        </div>
      </div>
      <RunList profile={profile} openIn="workspace" />
    </>
  )
}

function OutputView({ output }: { output: unknown }) {
  const text = typeof output === 'string' ? output : JSON.stringify(output, null, 2)
  const shown = text.length > MAX_OUTPUT_CHARS ? `${text.slice(0, MAX_OUTPUT_CHARS)}\n…` : text
  return <pre className="output">{shown}</pre>
}

interface StepCardProps {
  step: PlanStep
  /** "Replaced by replan 1" or "Added by replan 1"; null for a step of the original plan that still stands. */
  mark: string | null
  retry?: () => ReturnType<typeof api.retryStep>
  reload: () => void
}

function StepCard({ step, mark, retry, reload }: StepCardProps) {
  const action = useAction(reload)
  const app = step.tool?.split('.')[0] ?? ''
  const connector = ({ gmail: 'Google', calendar: 'Google', discord: 'Discord', slack: 'Slack', web: 'Web research', github: 'GitHub' } as Record<string, string>)[app] ?? app
  const endedBadly = ENDED_BADLY.has(step.status)
  const hasOutput = step.output !== undefined && step.output !== null
  return (
    <li className={`step-card tone-${stepTone(step.status)}`}>
      <div className="step-head">
        <span className="mono step-key">{step.key}</span>
        <b className="step-title">{step.title}</b>
        <StepStatusPill status={step.status} />
      </div>
      {mark && <span className="small muted">{mark}</span>}
      <div className="row small muted">
        <AgentChip agent={step.agent} />
        <span className="mono">{step.tool ?? 'reasoning step'}</span>
        <RiskBadge tier={step.risk_tier} />
        {step.depends_on.length > 0 && <span>after {step.depends_on.join(', ')}</span>}
        {step.started_at && <span className="num">{formatDuration(step.started_at, step.finished_at)}</span>}
        {step.attempts > 1 && <span className="num">{step.attempts} attempts</span>}
      </div>
      {endedBadly && step.error && <p className="step-error">{step.error.message}</p>}
      {retry && step.tool && step.status === 'failed' && step.risk_tier === 'read' && !step.requires_approval &&
        ['not_connected', 'transient'].includes(step.error?.class ?? '') && (
          <div className="row">
            {step.error?.class === 'not_connected' && <a className="btn" href="#integrations">Reconnect {connector}</a>}
            <button className="btn" disabled={action.busy} onClick={() => void action.run(retry, () => null)}>Retry step</button>
          </div>
      )}
      <NoticeView notice={action.notice} />
      {!endedBadly && step.summary && <p className="step-summary">{step.summary}</p>}
      {step.verification && (
        <span className="small verified">
          <Icon name="check" />
          Checked: {step.verification}
        </span>
      )}
      {step.status === 'awaiting_approval' && (
        <a className="btn" href="#approvals" style={{ alignSelf: 'flex-start' }}>
          <Icon name="approvals" />
          Review in Approval Center
        </a>
      )}
      {hasOutput && (
        <details className="step-output">
          <summary>Output</summary>
          <OutputView output={step.output} />
        </details>
      )}
    </li>
  )
}

function Progress({ steps }: { steps: PlanStep[] }) {
  const done = steps.filter((s) => s.status === 'succeeded').length
  return (
    <div className="stack" style={{ gap: 6 }}>
      <div className="meter" role="img" aria-label={`${done} of ${steps.length} steps done`}>
        {steps.map((s) => (
          <span key={s.key} className={`meter-seg tone-${stepTone(s.status)}`} title={`${s.key}: ${stepLabel(s.status)}`} />
        ))}
      </div>
      <span className="small muted num">
        {done} of {steps.length} steps done
      </span>
    </div>
  )
}

function RunDetail({ profile, runId }: { profile: Profile; runId: string }) {
  const run = usePolled(
    () => api.getRun(profile.profile_id, runId),
    `run:${runId}`,
    (data) => {
      if (data === null) return RETRY_MS
      if (isActive(data)) return ACTIVE_POLL_MS
      return data.status === 'QUEUED' ? QUEUED_POLL_MS : null
    }
  )
  const [busy, setBusy] = useState<'start' | 'cancel' | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [confirmingCancel, setConfirmingCancel] = useState(false)

  async function act(kind: 'start' | 'cancel'): Promise<void> {
    setBusy(kind)
    setActionError(null)
    try {
      const result =
        kind === 'start' ? await api.startRun(profile.profile_id, runId) : await api.cancelRun(profile.profile_id, runId)
      if (!result.ok) setActionError(errorMessage(result, `Could not ${kind} the run.`))
    } catch (error: unknown) {
      setActionError(describeError(error))
    } finally {
      setBusy(null)
      setConfirmingCancel(false)
      run.reload()
    }
  }

  if (run.loading) {
    return (
      <div className="panel" aria-busy="true">
        <div className="panel-body">
          <div className="skeleton w60" />
          <div className="skeleton w80" />
        </div>
      </div>
    )
  }
  if (!run.data) {
    return (
      <Callout tone="danger" role="alert">
        {run.error ?? 'This run could not be loaded.'} <a href="#workspace">Back to all runs</a>
      </Callout>
    )
  }
  return (
    <RunView
      run={run.data}
      profileId={profile.profile_id}
      isAuditor={profile.role === 'auditor'}
      canManage={profile.role === 'admin'}
      reload={run.reload}
      busy={busy}
      actionError={actionError ?? run.error}
      confirmingCancel={confirmingCancel}
      onStart={() => void act('start')}
      onAskCancel={() => setConfirmingCancel(true)}
      onKeepRunning={() => setConfirmingCancel(false)}
      onCancel={() => void act('cancel')}
    />
  )
}

interface RunViewProps {
  run: Run
  profileId: string
  isAuditor: boolean
  canManage: boolean
  reload: () => void
  busy: 'start' | 'cancel' | null
  actionError: string | null
  confirmingCancel: boolean
  onStart: () => void
  onAskCancel: () => void
  onKeepRunning: () => void
  onCancel: () => void
}

function RunView(props: RunViewProps) {
  const { run, profileId, isAuditor, busy, actionError, confirmingCancel } = props
  const waiting = run.steps.filter((s) => s.status === 'awaiting_approval')
  const isOwner = run.profile_id === profileId
  const canAct = !isAuditor && (props.canManage || isOwner)
  const replans = run.replans ?? []
  return (
    <>
      <div className="stack" style={{ gap: 12 }}>
        <a className="small back-link" href="#workspace">
          ← All runs
        </a>
        <div className="screen-head run-head">
          <div className="stack" style={{ gap: 6, minWidth: 0, flex: 1 }}>
            <div className="row">
              <RunStatusPill status={run.status} />
              <span className="small muted mono">{shortId(run.run_id)}</span>
              {run.started_at && (
                <span className="small muted num">
                  started {formatTime(run.started_at)} · {formatDuration(run.started_at, run.finished_at)}
                </span>
              )}
            </div>
            <h1 className="screen-title run-goal">{run.goal_text}</h1>
            {run.summary && <p className="screen-sub" style={{ margin: 0 }}>{run.summary}</p>}
          </div>
          <div className="row">
            <a className="btn" href={`#orchestration/${run.run_id}`}>
              <Icon name="graph" />
              Graph view
            </a>
            {canAct && run.status === 'PLAN_READY' && run.missing_connectors.length === 0 && (
              <button className="btn btn-primary" type="button" disabled={busy !== null} onClick={props.onStart}>
                {busy === 'start' ? 'Starting…' : 'Run plan'}
              </button>
            )}
            {canAct && CANCELLABLE.has(run.status) && !confirmingCancel && (
              <button className="btn" type="button" disabled={busy !== null} onClick={props.onAskCancel}>
                <Icon name="x" />
                Cancel run
              </button>
            )}
          </div>
        </div>
      </div>

      {confirmingCancel && (
        <Callout tone="warn" role="alert">
          <b>Cancel this run?</b>
          <span className="small">
            Steps already running finish on their own; nothing else starts, and pending approvals are withdrawn.
          </span>
          <div className="row">
            <button className="btn" type="button" onClick={props.onKeepRunning}>
              Keep running
            </button>
            <button className="btn btn-danger" type="button" disabled={busy !== null} onClick={props.onCancel}>
              {busy === 'cancel' ? 'Cancelling…' : 'Yes, cancel the run'}
            </button>
          </div>
        </Callout>
      )}
      {actionError && (
        <Callout tone="danger" role="alert">
          {actionError}
        </Callout>
      )}
      {run.status === 'PLAN_READY' && run.missing_connectors.length > 0 && (
        <Callout tone="warn">
          <b>Connect {run.missing_connectors.join(', ')} before running this plan.</b>
          <span className="small">
            Open <a href="#integrations">Integrations</a>, connect the app, then come back.
          </span>
        </Callout>
      )}
      <QueuedNotice run={run} canCancel={canAct} />
      <RunLimitNotice run={run} />
      {waiting.length > 0 && (
        <Callout tone="warn" role="status">
          <b>
            {waiting.length === 1 ? '1 action is' : `${waiting.length} actions are`} waiting for your approval.
          </b>
          <span className="small">
            Nothing is sent until you approve it in the <a href="#approvals">Approval Center</a>.
          </span>
        </Callout>
      )}

      {run.steps.length > 0 && <Progress steps={run.steps} />}
      {run.final_report && <FinalReportPanel report={run.final_report} />}
      {run.final_report && run.profile_id === profileId && (
        <RunFeedback key={run.run_id} profileId={profileId} runId={run.run_id} />
      )}

      <section className="stack" aria-labelledby="timeline-title">
        <h2 id="timeline-title" className="label">
          Steps
        </h2>
        <ol className="timeline">
          {run.steps.map((step) => (
            <StepCard key={step.key} step={step} mark={replanMark(step, replans)} reload={props.reload}
              retry={canAct && run.status !== 'CANCELLED' && !step.superseded_by
                ? () => api.retryStep(profileId, run.run_id, step.key) : undefined} />
          ))}
        </ol>
      </section>
      <ReplanHistory replans={replans} />
      {run.resources && <RunResourcesPanel resources={run.resources} />}
      <RunMemoryUsed profileId={profileId} runId={run.run_id} status={run.status} />
      {isOwner && !isAuditor && DELETABLE.has(run.status) && (
        <DeleteRun profileId={profileId} runId={run.run_id} onDeleted={() => navigate('workspace')} />
      )}
    </>
  )
}
