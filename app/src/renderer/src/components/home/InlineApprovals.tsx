/**
 * A run's pending approvals, inline in the conversation. Each card is the Approval Center's card: approving goes through
 * api.decide, which shows the native confirmation dialog first; rejecting asks for an optional reason. A new request is
 * brought into view and focused, unless the person is typing somewhere (then it is only announced).
 */
import { useEffect, useRef, useState } from 'react'
import type { Approval, Profile } from '../../../../shared/api'
import { ApprovalCard, useNow, type ApprovalNotice } from '../ApprovalCard'
import { Callout } from '../ui'
import { focusComposer, focusIsLost, isTyping } from './focus'

const CLOCK_TICK_MS = 5000

interface InlineApprovalsProps {
  approvals: Approval[]
  profile: Profile
  onDecided: () => void
  announce: (text: string) => void
}

export function InlineApprovals({ approvals, profile, onDecided, announce }: InlineApprovalsProps) {
  const now = useNow(CLOCK_TICK_MS)
  const [decided, setDecided] = useState<ReadonlySet<string>>(new Set())
  const [notice, setNotice] = useState<ApprovalNotice | null>(null)
  const seen = useRef<Set<string>>(new Set())
  const listRef = useRef<HTMLDivElement>(null)
  const waiting = approvals.filter((a) => !decided.has(a.approval_id))

  useEffect(() => {
    const fresh = waiting.find((a) => !seen.current.has(a.approval_id))
    for (const a of waiting) seen.current.add(a.approval_id)
    if (!fresh) return
    announce(`Approval needed: ${fresh.payload.title}`)
    if (isTyping()) return
    const card = listRef.current?.querySelector<HTMLElement>(`[data-approval-id="${fresh.approval_id}"]`)
    if (!card) return
    card.focus()
    if (typeof card.scrollIntoView === 'function') card.scrollIntoView({ block: 'center' })
  }, [waiting, announce])

  function handleDecided(approvalId: string, next: ApprovalNotice): void {
    setDecided((current) => new Set([...current, approvalId]))
    setNotice(next)
    announce(next.text)
    onDecided()
    // The decided card is removed with the focus in it: continue at the next request, or back at the composer.
    window.setTimeout(() => {
      if (!focusIsLost()) return
      const nextCard = listRef.current?.querySelector<HTMLElement>('[data-approval-id]')
      if (nextCard) nextCard.focus()
      else focusComposer()
    }, 0)
  }

  if (waiting.length === 0 && !notice) return null
  return (
    <div className="home-approvals" ref={listRef}>
      {notice && (
        <Callout tone={notice.tone} role={notice.tone === 'danger' ? 'alert' : 'status'}>
          {notice.text}
        </Callout>
      )}
      {waiting.map((approval) => (
        <ApprovalCard
          key={approval.approval_id}
          approval={approval}
          profile={profile}
          now={now}
          highlighted={false}
          onDecided={(next) => handleDecided(approval.approval_id, next)}
        />
      ))}
    </div>
  )
}
