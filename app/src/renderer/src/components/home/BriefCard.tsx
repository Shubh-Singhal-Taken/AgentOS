/**
 * The morning brief on a new conversation: an invitation while it is off, the next time while it is on, and today's
 * brief once it exists (ready, needs a look, or could not be prepared). Opening a brief opens its conversation.
 */
import { useState } from 'react'
import { Callout } from '../ui'
import { briefView, outcomeText, type BriefView } from './brief'
import { useBrief, type BriefControl } from './useBrief'

const TIME_FORMAT = /^([01]\d|2[0-3]):[0-5]\d$/
const OFF_DETAIL =
  'At the time you choose, AgentOS starts a new conversation that reads today’s calendar, unread email and Slack ' +
  'mentions, and sums up what needs you. It runs by itself only when every step just reads; otherwise it waits for you.'
const PREPARING = 'Preparing your brief. This can take up to a minute.'

interface BriefCardProps {
  profileId: string
  onOpenThread: (threadId: string) => void
  /** A brief was prepared: a new conversation exists. */
  onThreadsChanged: () => void
  now?: Date
}

interface TimeFieldProps {
  value: string
  onChange: (value: string) => void
  disabled: boolean
}

function TimeField({ value, onChange, disabled }: TimeFieldProps) {
  return (
    <label className="home-brief-time">
      <span className="small muted">Time</span>
      <input
        className="input"
        type="time"
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value)}
      />
    </label>
  )
}

function statusText(view: BriefView, busy: BriefControl['busy']): { title: string; detail: string } {
  if (busy === 'preparing') return { title: 'Preparing your brief…', detail: PREPARING }
  if (view.kind === 'off') return { title: 'Get a brief each morning', detail: OFF_DETAIL }
  if (view.kind === 'waiting') return { title: `Next brief at ${view.time}`, detail: '' }
  return outcomeText(view.record)
}

export function BriefCard({ profileId, onOpenThread, onThreadsChanged, now = new Date() }: BriefCardProps) {
  const control = useBrief(profileId)
  const [time, setTime] = useState<string | null>(null)
  const [editing, setEditing] = useState(false)

  if (control.loadError) {
    return (
      <section className="home-brief" aria-label="Morning brief">
        <p className="small muted" role="alert">
          The morning brief could not be loaded: {control.loadError}
        </p>
        <div className="home-brief-actions">
          <button className="btn" type="button" onClick={control.reload}>
            Try again
          </button>
        </div>
      </section>
    )
  }
  if (!control.brief) return null

  const view = briefView(control.brief, now)
  const chosen = time ?? view.time
  const busy = control.busy !== null
  const validTime = TIME_FORMAT.test(chosen)
  const status = statusText(view, control.busy)
  const record = view.kind === 'today' ? view.record : null

  async function handlePrepare(): Promise<void> {
    const prepared = await control.prepare()
    if (!prepared) return
    // Opening the conversation refreshes the list too; if the person has moved on, only refresh it.
    if (prepared.thread_id && control.alive.current) onOpenThread(prepared.thread_id)
    else onThreadsChanged()
  }

  async function handleSave(enabled: boolean): Promise<void> {
    const saved = await control.save(enabled, validTime ? chosen : view.time)
    if (saved) setEditing(false)
  }

  const timeForm = (
    <div className="home-brief-form">
      <TimeField value={chosen} onChange={setTime} disabled={busy} />
      {view.kind === 'off' ? (
        <button className="btn btn-primary" type="button" disabled={busy || !validTime} onClick={() => void handleSave(true)}>
          {control.busy === 'saving' ? 'Turning on…' : 'Turn on'}
        </button>
      ) : (
        <>
          <button className="btn btn-primary" type="button" disabled={busy || !validTime} onClick={() => void handleSave(true)}>
            Save time
          </button>
          <button className="btn" type="button" disabled={busy} onClick={() => void handleSave(false)}>
            Turn off
          </button>
          <button className="btn home-brief-quiet" type="button" disabled={busy} onClick={() => setEditing(false)}>
            Cancel
          </button>
        </>
      )}
    </div>
  )

  return (
    <section className="home-brief" aria-labelledby="home-brief-label" aria-busy={control.busy === 'preparing'}>
      <h2 id="home-brief-label" className="label home-brief-label">
        Morning brief
      </h2>
      <div className="home-brief-status" aria-live="polite">
        <p className={`home-brief-title is-${record?.outcome ?? view.kind}`}>{status.title}</p>
        {status.detail && <p className="home-brief-detail small muted">{status.detail}</p>}
      </div>
      {view.kind === 'off' || editing ? (
        timeForm
      ) : (
        <div className="home-brief-actions">
          {record && record.outcome !== 'failed' && record.thread_id && (
            <button className="btn btn-primary" type="button" onClick={() => onOpenThread(record.thread_id as string)}>
              Open
            </button>
          )}
          {(view.kind === 'waiting' || record?.outcome === 'failed') && (
            <button className="btn" type="button" disabled={busy} onClick={() => void handlePrepare()}>
              {control.busy === 'preparing' ? 'Preparing…' : record ? 'Try again' : 'Prepare now'}
            </button>
          )}
          <button className="btn home-brief-quiet" type="button" disabled={busy} onClick={() => setEditing(true)}>
            Change time or turn off
          </button>
        </div>
      )}
      {control.actionError && (
        <Callout tone="danger" role="alert">
          {control.actionError}
        </Callout>
      )}
    </section>
  )
}
