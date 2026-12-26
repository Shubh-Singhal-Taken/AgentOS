/**
 * One pending approval request with its exact payload, and the decision controls. Approving goes through api.decide,
 * which first shows a native confirmation dialog in the main process; rejecting can carry a reason; editing replaces
 * the request with a new one. Used by the Approval Center and inline in a Home conversation.
 */
import { useEffect, useState, type FormEvent } from 'react'
import type { Approval, Decision, Profile } from '../../../shared/api'
import { ArgEditor, PayloadView } from './ApprovalPayload'
import { AGENTS, Callout, Icon, RiskBadge } from './ui'
import { api, describeError, errorMessage } from '../lib/api'
import { shortId, timeLeft } from '../lib/format'

export interface ApprovalNotice {
  tone: 'ok' | 'info' | 'danger'
  text: string
  runId?: string
}

/** The current time, refreshed every intervalMs (for expiry countdowns). */
export function useNow(intervalMs: number): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), intervalMs)
    return () => window.clearInterval(id)
  }, [intervalMs])
  return now
}

const DECIDED_VERB: Record<Decision, string> = { approve: 'Approved', reject: 'Rejected', edit: 'Edited' }
const DECIDED_NEXT: Record<Decision, string> = {
  approve: 'It is running now.',
  reject: 'It will not run.',
  edit: 'Review the new request below.'
}

export interface ApprovalCardProps {
  approval: Approval
  profile: Profile
  now: number
  highlighted: boolean
  onDecided: (notice: ApprovalNotice) => void
}

export function ApprovalCard({ approval, profile, now, highlighted, onDecided }: ApprovalCardProps) {
  const [mode, setMode] = useState<'view' | 'reject' | 'edit'>('view')
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState<Decision | null>(null)
  const [notice, setNotice] = useState<ApprovalNotice | null>(null)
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
        {approval.reissued_from && (
          <span className="small muted">
            Asked again for an expired request ({shortId(approval.reissued_from)}): the identical payload, which still
            needs approval.
          </span>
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
