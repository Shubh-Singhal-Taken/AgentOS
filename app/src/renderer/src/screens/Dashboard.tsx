/**
 * Dashboard (SCR-01): what needs you now, what is running, what finished, goals you often run, and whether your apps
 * are connected. Every number comes from the backend; nothing here is estimated.
 */
import type { ReactNode } from 'react'
import type { Approval, Connector, Profile, Run } from '../../../shared/api'
import { navigate } from '../components/Shell'
import { SetupChecklist } from '../components/SetupChecklist'
import { RunStatusPill } from '../components/status'
import { Callout } from '../components/ui'
import { NoticeView, useAction } from '../components/useAction'
import { api, TERMINAL_STATUSES } from '../lib/api'
import { formatTime, timeLeft } from '../lib/format'
import { usePolled } from '../lib/usePolled'

const REFRESH_MS = 5000
const CONNECTOR_REFRESH_MS = 30000
const RUNS_LOADED = 20
const RECENT = 5

function Stat({ value, label, href }: { value: number | string; label: string; href: string }) {
  return (
    <a className="stat" href={href}>
      <span className="stat-value num">{value}</span>
      <span className="small muted">{label}</span>
    </a>
  )
}

function Panel({ id, title, href, link, children }: { id: string; title: string; href: string; link: string; children: ReactNode }) {
  return (
    <section className="panel" aria-labelledby={id}>
      <div className="panel-body stack">
        <div className="row">
          <h2 id={id} className="connector-title" style={{ flex: 1 }}>
            {title}
          </h2>
          <a className="small cell-link" href={href}>
            {link}
          </a>
        </div>
        {children}
      </div>
    </section>
  )
}

function RunLines({ runs, empty }: { runs: Run[]; empty: string }) {
  if (runs.length === 0) return <p className="small muted" style={{ margin: 0 }}>{empty}</p>
  return (
    <ul className="settings-list">
      {runs.map((run) => (
        <li key={run.run_id} className="row">
          <RunStatusPill status={run.status} />
          <a className="cell-link truncate" style={{ flex: 1, minWidth: 0 }} href={`#workspace/${run.run_id}`}>
            {run.goal_text}
          </a>
          <span className="small muted num">{formatTime(run.updated_at)}</span>
        </li>
      ))}
    </ul>
  )
}

function ApprovalLines({ approvals }: { approvals: Approval[] }) {
  if (approvals.length === 0) return <p className="small muted" style={{ margin: 0 }}>Nothing is waiting for you.</p>
  return (
    <ul className="settings-list">
      {approvals.map((approval) => {
        const left = timeLeft(approval.expires_at)
        return (
          <li key={approval.approval_id} className="row">
            <span className="stack" style={{ gap: 0, flex: 1, minWidth: 0 }}>
              <a className="cell-link truncate" href="#approvals">
                {approval.payload.title}
              </a>
              <span className="small muted truncate">{approval.goal_text}</span>
            </span>
            <span className={`small num ${left.urgent ? 'urgent' : 'muted'}`}>{left.text}</span>
          </li>
        )
      })}
    </ul>
  )
}

function AppLines({ connectors }: { connectors: Connector[] }) {
  return (
    <ul className="settings-list">
      {connectors.map((c) => (
        <li key={c.name} className="row">
          <span style={{ flex: 1 }}>{c.label}</span>
          <span className={`pill ${c.ready ? 'st-succeeded' : 'st-pending'}`}>{c.ready ? 'Connected' : 'Not connected'}</span>
        </li>
      ))}
    </ul>
  )
}

function Recommendations({ profile }: { profile: Profile }) {
  const recs = usePolled(() => api.recommendations(profile.profile_id), `recs:${profile.profile_id}`, () => null)
  const { busy, notice, run } = useAction(recs.reload)
  const items = recs.data ?? []
  const canRun = profile.role !== 'auditor'

  function planAgain(goal: string): void {
    void run(() => api.submitGoal(profile.profile_id, goal), (data) => {
      navigate('workspace', data.run_id)
      return null
    })
  }

  return (
    <Panel id="dash-recs" title="Goals you often run" href="#command" link="New goal">
      {items.length === 0 ? (
        <p className="small muted" style={{ margin: 0 }}>
          Goals you run three times or more appear here, ready to plan again with one click.
        </p>
      ) : (
        <ul className="settings-list">
          {items.map((item) => (
            <li key={item.goal_text} className="row">
              <span className="stack" style={{ gap: 0, flex: 1, minWidth: 0 }}>
                <span className="truncate">{item.goal_text}</span>
                <span className="small muted">
                  Run {item.runs} times, last {formatTime(item.last_at)}
                </span>
              </span>
              {canRun && (
                <button className="btn" type="button" disabled={busy} onClick={() => planAgain(item.goal_text)}>
                  Plan it again
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      <NoticeView notice={notice} />
    </Panel>
  )
}

export function Dashboard({ profile }: { profile: Profile }) {
  const runs = usePolled(() => api.listRuns(profile.profile_id, RUNS_LOADED), `dash-runs:${profile.profile_id}`, () => REFRESH_MS)
  const approvals = usePolled(
    () => api.listApprovals(profile.profile_id, 'pending'),
    `dash-approvals:${profile.profile_id}`,
    () => REFRESH_MS
  )
  const connectors = usePolled(
    () => api.connectors(profile.profile_id),
    `dash-apps:${profile.profile_id}`,
    () => CONNECTOR_REFRESH_MS
  )
  const all = runs.data ?? []
  const open = all.filter((run) => !TERMINAL_STATUSES.has(run.status))
  const finished = all.filter((run) => TERMINAL_STATUSES.has(run.status)).slice(0, RECENT)
  const pending = approvals.data ?? []
  const apps = connectors.data ?? []
  const error = runs.error ?? approvals.error ?? connectors.error

  return (
    <>
      <div className="screen-head">
        <div>
          <h1 className="screen-title">Dashboard</h1>
          <p className="screen-sub" style={{ margin: 0 }}>
            Hello, {profile.display_name}. Here is what needs you and what AgentOS is doing.
          </p>
        </div>
        {profile.role !== 'auditor' && (
          <a className="btn btn-primary" href="#command">
            New goal
          </a>
        )}
      </div>
      {error && (
        <Callout tone="danger" role="alert">
          {error}
        </Callout>
      )}
      <div className="stats">
        <Stat value={pending.length} label="approvals waiting for you" href="#approvals" />
        <Stat value={open.length} label="runs open (planned or running)" href="#workspace" />
        <Stat value={`${apps.filter((c) => c.ready).length} of ${apps.length}`} label="apps connected" href="#integrations" />
      </div>
      {profile.role !== 'auditor' && <SetupChecklist key={profile.profile_id} profile={profile} connectors={connectors.data} />}
      <div className="settings-grid">
        <Panel id="dash-approvals" title="Needs your approval" href="#approvals" link="Approval Center">
          <ApprovalLines approvals={pending} />
        </Panel>
        <Panel id="dash-open" title="In progress" href="#workspace" link="All runs">
          <RunLines runs={open} empty="Nothing is planned or running." />
        </Panel>
        <Panel id="dash-recent" title="Recently finished" href="#workspace" link="All runs">
          <RunLines runs={finished} empty="No finished runs yet. Start one from the Command Center." />
        </Panel>
        <Recommendations profile={profile} />
        <Panel id="dash-apps" title="Apps" href="#integrations" link="Integrations">
          <AppLines connectors={apps} />
        </Panel>
      </div>
    </>
  )
}
