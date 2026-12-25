/** Delete one of your own runs after an in-app confirmation. The plan, approvals, tool calls and memory learned from the
 * run go; the audit log keeps its history. Shown only to the run's owner, and only while nothing is running. */
import { useState } from 'react'
import type { RunStatus } from '../../../shared/api'
import { api, describeError, errorMessage } from '../lib/api'
import { Callout, Icon } from './ui'

/** Statuses in which a run is not being worked on, so the backend allows deleting it. */
export const DELETABLE: ReadonlySet<RunStatus> = new Set([
  'CLARIFYING',
  'PLAN_READY',
  'SUCCEEDED',
  'PARTIALLY_SUCCEEDED',
  'FAILED',
  'CANCELLED'
])

interface DeleteRunProps {
  profileId: string
  runId: string
  /** Called once the run is gone (the screen then leaves it). */
  onDeleted: () => void
}

export function DeleteRun({ profileId, runId, onDeleted }: DeleteRunProps) {
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function handleDelete(): Promise<void> {
    setBusy(true)
    setError(null)
    try {
      const result = await api.deleteRun(profileId, runId)
      if (result.ok) {
        onDeleted()
        return
      }
      setError(errorMessage(result, 'The run was not deleted.'))
      setConfirming(false)
    } catch (caught: unknown) {
      setError(describeError(caught))
      setConfirming(false)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="stack" aria-labelledby="delete-run-title">
      <h2 id="delete-run-title" className="label">
        Delete run
      </h2>
      {!confirming && (
        <button className="btn" type="button" style={{ alignSelf: 'flex-start' }} onClick={() => setConfirming(true)}>
          <Icon name="x" />
          Delete run…
        </button>
      )}
      {confirming && (
        <Callout tone="warn" role="alert">
          <b>Delete this run?</b>
          <span className="small">
            This removes its plan, step outputs, approval requests, tool-call records and any memory learned from it.
            It cannot be undone. The audit log keeps its history of what happened, as short excerpts and metadata.
          </span>
          <div className="row">
            <button className="btn" type="button" disabled={busy} onClick={() => setConfirming(false)}>
              Keep the run
            </button>
            <button className="btn btn-danger" type="button" disabled={busy} onClick={() => void handleDelete()}>
              {busy ? 'Deleting…' : 'Yes, delete the run'}
            </button>
          </div>
        </Callout>
      )}
      {error && (
        <Callout tone="danger" role="alert">
          {error}
        </Callout>
      )}
    </section>
  )
}
