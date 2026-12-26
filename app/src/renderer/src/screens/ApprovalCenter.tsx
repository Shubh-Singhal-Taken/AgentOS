/**
 * Approval Center (SCR-07): every high-impact action waits here with its exact payload. Approving opens a native
 * confirmation dialog (main process); rejecting can carry a reason; editing replaces the request with a new one.
 */
import { useEffect, useRef, useState } from 'react'
import type { Approval, Profile } from '../../../shared/api'
import { ApprovalCard, useNow, type ApprovalNotice } from '../components/ApprovalCard'
import { ApprovalHistory } from '../components/ApprovalHistory'
import { Callout, Icon } from '../components/ui'
import { api } from '../lib/api'
import { shortId } from '../lib/format'
import { usePolled } from '../lib/usePolled'

const PENDING_POLL_MS = 3000
const HISTORY_POLL_MS = 10000
const CLOCK_TICK_MS = 5000
/** Runs loaded to tell which expired requests belong to this profile's own runs (the backend's maximum page). */
const OWN_RUNS_LIMIT = 100

/** A request to bring one approval into view: the approval notification was clicked. The token changes on every click,
 * so a second click on the same notification brings it back into view again. */
export type ApprovalFocus = { id: string; token: number }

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
  const [notice, setNotice] = useState<ApprovalNotice | null>(null)
  const [focusNotice, setFocusNotice] = useState<string | null>(null)
  const [highlightId, setHighlightId] = useState<string | null>(null)
  // The request made by "Request again", and the notification link that was open at the time: the person's own click
  // wins over that link until another notification is clicked.
  const [asked, setAsked] = useState<{ id: string; focusKey: string | null } | null>(null)
  const focusedAsk = useRef<string | null>(null)
  const ownRuns = usePolled(
    () => api.listRuns(profile.profile_id, OWN_RUNS_LIMIT),
    `approval-runs:${profile.profile_id}`,
    () => HISTORY_POLL_MS
  )
  const now = useNow(CLOCK_TICK_MS)
  const waiting = pending.data ?? []
  const decided = (all.data ?? []).filter((a) => a.status !== 'pending').slice(0, 25)
  const focusKey = focus ? `${focus.id}:${focus.token}` : null
  const userSelected = asked !== null && asked.focusKey === focusKey
  const ownRunIds = new Set((ownRuns.data ?? []).filter((r) => r.profile_id === profile.profile_id).map((r) => r.run_id))
  const askedAgainIds = new Set((all.data ?? []).map((a) => a.reissued_from).filter((id): id is string => Boolean(id)))

  function canAskAgain(approval: Approval): boolean {
    return (
      profile.role !== 'auditor' &&
      approval.status === 'expired' &&
      ownRunIds.has(approval.run_id) &&
      !askedAgainIds.has(approval.approval_id)
    )
  }

  // Deep link: once the lists have loaded, scroll to, highlight and focus the linked request. When it is not on the
  // screen any more (decided, expired, replaced, or another profile's), say so instead of leaving the click unexplained.
  useEffect(() => {
    if (!focus || userSelected || pending.loading || all.loading) return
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
  }, [focus, userSelected, pending.loading, pending.data, all.loading, all.data])

  // After "Request again": once the new pending request is on screen, bring it into view and focus it (once).
  useEffect(() => {
    if (!asked || focusedAsk.current === asked.id) return
    const card = document.querySelector<HTMLElement>(`[data-approval-id="${asked.id}"]`)
    if (!card) return
    focusedAsk.current = asked.id
    setFocusNotice(null)
    setHighlightId(asked.id)
    card.focus()
    if (typeof card.scrollIntoView === 'function') card.scrollIntoView({ block: 'center' })
  }, [asked, pending.data])

  function handleDecided(next: ApprovalNotice): void {
    setNotice(next)
    pending.reload()
    all.reload()
    onChanged()
  }

  function handleAskedAgain(fresh: Approval): void {
    setNotice({
      tone: 'ok',
      text: `Asked again for “${fresh.payload.title}”. The new request below has the identical payload and still needs your approval; nothing runs until you approve it.`,
      runId: fresh.run_id
    })
    setAsked({ id: fresh.approval_id, focusKey })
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
      <ApprovalHistory
        profileId={profile.profile_id}
        approvals={decided}
        canAskAgain={canAskAgain}
        onAskedAgain={handleAskedAgain}
      />
    </>
  )
}
