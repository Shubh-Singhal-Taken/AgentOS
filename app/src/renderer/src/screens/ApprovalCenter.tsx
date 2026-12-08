/**
 * Approval Center (SCR-07): every high-impact action waits here with its exact payload. Approving opens a native
 * confirmation dialog (main process); rejecting can carry a reason; editing replaces the request with a new one.
 */
import { useEffect, useState, type FormEvent } from 'react'
import type { Approval, Decision, Profile } from '../../../shared/api'
import { ApprovalStatusPill } from '../components/status'
import { AGENTS, Callout, Icon, RiskBadge } from '../components/ui'
import { api, describeError, errorMessage } from '../lib/api'
import { formatTime, shortId, timeLeft } from '../lib/format'
import { usePolled } from '../lib/usePolled'

const PENDING_POLL_MS = 3000
const HISTORY_POLL_MS = 10000
const CLOCK_TICK_MS = 5000
const LONG_TEXT = 80

/** A request to bring one approval into view: the approval notification was clicked. The token changes on every click,
 * so a second click on the same notification brings it back into view again. */
export type ApprovalFocus = { id: string; token: number }

interface Notice {
  tone: 'ok' | 'info' | 'danger'
  text: string
  runId?: string
}

function useNow(intervalMs: number): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), intervalMs)
    return () => window.clearInterval(id)
  }, [intervalMs])
  return now
}

function asText(value: unknown): string {
  return typeof value === 'string' ? value : JSON.stringify(value, null, 2)
}

function PayloadView({ args }: { args: Record<string, unknown> }) {
  return (
    <dl className="payload">
      {Object.entries(args).map(([key, value]) => {
        const text = Array.isArray(value) && value.every((v) => typeof v === 'string') ? value.join(', ') : asText(value)
        const isBlock = text.includes('\n') || text.length > LONG_TEXT
        return (
          <div key={key} className="payload-row">
            <dt className="mono">{key}</dt>
            <dd>{isBlock ? <pre className="output">{text}</pre> : <span className="payload-value">{text}</span>}</dd>
          </div>
        )
      })}
    </dl>
  )
}

interface ArgEditorProps {
  args: Record<string, unknown>
  busy: boolean
  onSave: (edited: Record<string, unknown>) => void
  onCancel: () => void
}

function ArgEditor({ args, busy, onSave, onCancel }: ArgEditorProps) {
  const [fields, setFields] = useState<Record<string, string>>(() =>
    Object.fromEntries(Object.entries(args).map(([k, v]) => [k, asText(v)]))
  )
  const [error, setError] = useState<string | null>(null)

  function handleSubmit(event: FormEvent): void {
    event.preventDefault()
    const edited: Record<string, unknown> = {}
    for (const [key, original] of Object.entries(args)) {
      const raw = fields[key] ?? ''
      if (typeof original === 'string') {
        edited[key] = raw
        continue
      }
      try {
        edited[key] = JSON.parse(raw)
      } catch {
        setError(`“${key}” must be valid JSON, like the original value.`)
        return
      }
    }
    setError(null)
    onSave(edited)
  }

  return (
    <form className="stack" onSubmit={handleSubmit}>
      {Object.keys(args).map((key) => {
        const value = fields[key] ?? ''
        const rows = Math.min(12, Math.max(2, value.split('\n').length + Math.floor(value.length / 90)))
        return (
          <label key={key} className="stack" style={{ gap: 4 }}>
            <span className="mono small">{key}</span>
            <textarea
              className="input textarea"
              rows={rows}
              value={value}
              onChange={(event) => setFields((f) => ({ ...f, [key]: event.target.value }))}
            />
          </label>
        )
      })}
      {error && (
        <Callout tone="danger" role="alert">
          {error}
        </Callout>
      )}
      <p className="small muted" style={{ margin: 0 }}>
        Saving checks the new values and replaces this request with a new one. You still approve it separately.
      </p>
      <div className="row">
        <button className="btn" type="button" onClick={onCancel}>
          Discard changes
        </button>
        <button className="btn btn-primary" type="submit" disabled={busy}>
          {busy ? 'Saving…' : 'Save as a new request'}
        </button>
      </div>
    </form>
  )
}

const DECIDED_VERB: Record<Decision, string> = { approve: 'Approved', reject: 'Rejected', edit: 'Edited' }
const DECIDED_NEXT: Record<Decision, string> = {
  approve: 'It is running now.',
  reject: 'It will not run.',
  edit: 'Review the new request below.'
}

interface CardProps {
  approval: Approval
  profile: Profile
  now: number
  highlighted: boolean
  onDecided: (notice: Notice) => void
}

function ApprovalCard({ approval, profile, now, highlighted, onDecided }: CardProps) {
  const [mode, setMode] = useState<'view' | 'reject' | 'edit'>('view')
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState<Decision | null>(null)
  const [notice, setNotice] = useState<Notice | null>(null)
  const { payload } = approval
  const clock = timeLeft(approval.expires_at, now)
  const canDecide = profile.role !== 'auditor'

  async function decide(decision: Decision, extra: { reason?: string; args?: Record<string, unknown> } = {}) {
    setBusy(decision)
    setNotice(null)
    try {
      const result = await api.decide({
        profileId: profile.profile_id,
        approvalId: approval.approval_id,
        decision,
        payloadHash: approval.payload_hash,
        ...extra
      })
      if (result.ok) {
        onDecided({
          tone: 'ok',
          text: `${DECIDED_VERB[decision]} “${payload.title}”. ${DECIDED_NEXT[decision]}`,
          runId: approval.run_id
        })
      } else if (result.error?.class === 'cancelled') {
        setNotice({ tone: 'info', text: result.error.message })
      } else {
        setNotice({ tone: 'danger', text: errorMessage(result, 'The decision was not saved.') })
      }
    } catch (error: unknown) {
      setNotice({ tone: 'danger', text: describeError(error) })
    } finally {
      setBusy(null)
    }
  }

  function handleReject(event: FormEvent): void {
    event.preventDefault()
    void decide('reject', reason.trim() ? { reason: reason.trim() } : {})
  }

  return (
    <article
      className={`panel approval-card${highlighted ? ' is-highlighted' : ''}`}
      aria-labelledby={`approval-${approval.approval_id}`}
      data-approval-id={approval.approval_id}
      tabIndex={-1}
    >
      <div className="panel-body">
        <div className="row">
          <RiskBadge tier={payload.risk_tier} />
          <span className="chip chip-static">{payload.app}</span>
          <span className={`small num countdown ${clock.urgent ? 'urgent' : 'muted'}`}>
            <Icon name="clock" />
            {clock.expired ? 'Expired' : `Expires ${clock.text}`}
          </span>
          <span style={{ flex: 1 }} />
          <span className="small muted mono">{payload.step}</span>
        </div>
        <h2 id={`approval-${approval.approval_id}`} className="approval-title">
          {payload.title}
        </h2>
        <p className="small muted" style={{ margin: 0 }}>
          {AGENTS[payload.agent]?.name ?? payload.agent} agent · <span className="mono">{payload.tool}</span> · from
          the goal “{approval.goal_text}” · <a href={`#workspace/${approval.run_id}`}>open run</a>
        </p>
        {approval.edited_from && (
          <span className="small muted">Edited version of request {shortId(approval.edited_from)}.</span>
        )}

        {mode === 'edit' ? (
          <ArgEditor
            args={payload.args}
            busy={busy === 'edit'}
            onCancel={() => setMode('view')}
            onSave={(edited) => void decide('edit', { args: edited })}
          />
        ) : (
          <>
            <span className="label">Exactly what will be sent</span>
            <PayloadView args={payload.args} />
            <span className="small muted mono">payload hash {approval.payload_hash.slice(0, 16)}…</span>
          </>
        )}

        {notice && (
          <Callout tone={notice.tone} role={notice.tone === 'danger' ? 'alert' : 'status'}>
            {notice.text}
          </Callout>
        )}

        {canDecide && mode === 'reject' && (
          <form className="row" onSubmit={handleReject}>
            <label className="sr-only" htmlFor={`reason-${approval.approval_id}`}>
              Reason (optional)
            </label>
            <input
              id={`reason-${approval.approval_id}`}
              className="input"
              style={{ flex: 1, minWidth: 220 }}
              maxLength={500}
              placeholder="Reason (optional), e.g. wrong channel"
              value={reason}
              autoFocus
              onChange={(event) => setReason(event.target.value)}
            />
            <button className="btn" type="button" onClick={() => setMode('view')}>
              Back
            </button>
            <button className="btn btn-danger" type="submit" disabled={busy !== null}>
              {busy === 'reject' ? 'Rejecting…' : 'Reject action'}
            </button>
          </form>
        )}
        {canDecide && mode === 'view' && (
          <div className="row approval-actions">
            <button className="btn" type="button" disabled={busy !== null} onClick={() => setMode('reject')}>
              <Icon name="x" />
              Reject
            </button>
            <button className="btn" type="button" disabled={busy !== null} onClick={() => setMode('edit')}>
              <Icon name="pen" />
              Edit
            </button>
            <span style={{ flex: 1 }} />
            <button
              className="btn btn-primary"
              type="button"
              disabled={busy !== null || clock.expired}
              onClick={() => void decide('approve')}
            >
              <Icon name="check" />
              {busy === 'approve' ? 'Waiting for confirmation…' : 'Approve…'}
            </button>
          </div>
        )}
        {!canDecide && <span className="small muted">Auditors can review approvals but cannot decide them.</span>}
      </div>
    </article>
  )
}

function History({ approvals }: { approvals: Approval[] }) {
  if (approvals.length === 0) return null
  return (
    <section className="stack" aria-labelledby="history-title">
      <h2 id="history-title" className="label">
        Decided
      </h2>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th scope="col">Action</th>
              <th scope="col">Decision</th>
              <th scope="col">When</th>
              <th scope="col">Reason</th>
            </tr>
          </thead>
          <tbody>
            {approvals.map((a) => (
              <tr key={a.approval_id}>
                <td>
                  <a className="cell-link" href={`#workspace/${a.run_id}`}>
                    {a.payload.title}
                  </a>
                  <div className="small muted mono">{a.tool}</div>
                </td>
                <td>
                  <ApprovalStatusPill status={a.status} />
                </td>
                <td className="small muted num">{formatTime(a.decided_at)}</td>
                <td className="small">{a.reason ?? '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

interface ApprovalCenterProps {
  profile: Profile
  onChanged: () => void
  /** Set by a clicked approval notification: bring that request into view, or explain that it is gone. */
  focus?: ApprovalFocus | null
}

export function ApprovalCenter({ profile, onChanged, focus }: ApprovalCenterProps) {
  const pending = usePolled(
    () => api.listApprovals(profile.profile_id, 'pending'),
    `pending:${profile.profile_id}`,
    () => PENDING_POLL_MS
  )
  const all = usePolled(
    () => api.listApprovals(profile.profile_id),
    `approvals:${profile.profile_id}`,
    () => HISTORY_POLL_MS
  )
  const [notice, setNotice] = useState<Notice | null>(null)
  const [focusNotice, setFocusNotice] = useState<string | null>(null)
  const [highlightId, setHighlightId] = useState<string | null>(null)
  const now = useNow(CLOCK_TICK_MS)
  const waiting = pending.data ?? []
  const decided = (all.data ?? []).filter((a) => a.status !== 'pending').slice(0, 25)

  // Deep link: once the lists have loaded, scroll to, highlight and focus the linked request. When it is not on the
  // screen any more (decided, expired, replaced, or another profile's), say so instead of leaving the click unexplained.
  useEffect(() => {
    if (!focus || pending.loading || all.loading) return
    const card = document.querySelector<HTMLElement>(`[data-approval-id="${focus.id}"]`)
    if (card) {
      setFocusNotice(null)
      setHighlightId(focus.id)
      card.focus()
      if (typeof card.scrollIntoView === 'function') card.scrollIntoView({ block: 'center' })
      return
    }
    setHighlightId(null)
    const earlier = (all.data ?? []).find((a) => a.approval_id === focus.id)
    setFocusNotice(
      earlier
        ? `Request ${shortId(focus.id)} was already ${earlier.status}; it is in the decided list below.`
        : `Request ${shortId(focus.id)} is not waiting any more. It may have expired or been replaced; its outcome is in the audit log.`
    )
  }, [focus, pending.loading, pending.data, all.loading, all.data])

  function handleDecided(next: Notice): void {
    setNotice(next)
    pending.reload()
    all.reload()
    onChanged()
  }

  return (
    <>
      <div className="screen-head">
        <div>
          <h1 className="screen-title">Approvals</h1>
          <p className="screen-sub" style={{ margin: 0 }}>
            High-impact actions wait here. Nothing is sent, posted or deleted until you approve the exact payload.
          </p>
        </div>
      </div>
      {focusNotice && (
        <Callout tone="info" role="status">
          {focusNotice}
        </Callout>
      )}
      {notice && (
        <Callout tone={notice.tone} role="status">
          {notice.text}
          {notice.runId && (
            <a className="small" href={`#workspace/${notice.runId}`}>
              Follow the run
            </a>
          )}
        </Callout>
      )}
      {pending.error && (
        <Callout tone="danger" role="alert">
          {pending.error}
        </Callout>
      )}
      {pending.loading && (
        <div className="panel" aria-busy="true">
          <div className="panel-body">
            <div className="skeleton w80" />
            <div className="skeleton w60" />
          </div>
        </div>
      )}
      {!pending.loading && waiting.length === 0 && (
        <div className="panel empty">
          <Icon name="approvals" />
          <b>No actions are waiting.</b>
          <span className="small muted">When a run reaches a send, post, invite or delete step, it pauses here.</span>
        </div>
      )}
      {waiting.length > 0 && (
        <div className="stack" style={{ gap: 16 }}>
          {waiting.map((approval) => (
            <ApprovalCard
              key={approval.approval_id}
              approval={approval}
              profile={profile}
              now={now}
              highlighted={approval.approval_id === highlightId}
              onDecided={handleDecided}
            />
          ))}
        </div>
      )}
      <History approvals={decided} />
    </>
  )
}
