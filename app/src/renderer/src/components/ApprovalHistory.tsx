/** Decided approval requests. For an expired request of your own run, "Request again" asks for the identical action a
 * second time: a new pending request that still has to be approved through the usual native confirmation. */
import { useState } from 'react'
import type { Approval } from '../../../shared/api'
import { api, describeError, errorMessage } from '../lib/api'
import { formatTime, shortId } from '../lib/format'
import { ApprovalStatusPill } from './status'

interface RequestAgainProps {
  profileId: string
  approval: Approval
  onAskedAgain: (fresh: Approval) => void
}

function RequestAgainButton({ profileId, approval, onAskedAgain }: RequestAgainProps) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function handleClick(): Promise<void> {
    setBusy(true)
    setError(null)
    try {
      const result = await api.requestAgain(profileId, approval.approval_id)
      if (result.ok && result.data) onAskedAgain(result.data)
      else setError(errorMessage(result, 'It was not asked again.'))
    } catch (caught: unknown) {
      setError(describeError(caught))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="stack" style={{ gap: 4 }}>
      <button
        className="btn"
        type="button"
        disabled={busy}
        aria-label={`Request again: ${approval.payload.title}`}
        onClick={() => void handleClick()}
      >
        {busy ? 'Asking…' : 'Request again'}
      </button>
      <span className="small muted">Same exact payload; it still needs your approval.</span>
      {error && (
        <span className="small step-error" role="alert">
          {error}
        </span>
      )}
    </div>
  )
}

interface ApprovalHistoryProps {
  profileId: string
  approvals: Approval[]
  /** True for an expired request that the current profile may ask again (its own run, not asked again yet). */
  canAskAgain: (approval: Approval) => boolean
  onAskedAgain: (fresh: Approval) => void
}

export function ApprovalHistory({ profileId, approvals, canAskAgain, onAskedAgain }: ApprovalHistoryProps) {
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
              <th scope="col">Next</th>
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
                  {a.reissued_from && (
                    <div className="small muted">Asked again for an expired request ({shortId(a.reissued_from)}).</div>
                  )}
                </td>
                <td>
                  <ApprovalStatusPill status={a.status} />
                </td>
                <td className="small muted num">{formatTime(a.decided_at)}</td>
                <td className="small">{a.reason ?? '—'}</td>
                <td>
                  {canAskAgain(a) ? (
                    <RequestAgainButton profileId={profileId} approval={a} onAskedAgain={onAskedAgain} />
                  ) : (
                    <span className="small muted">—</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
