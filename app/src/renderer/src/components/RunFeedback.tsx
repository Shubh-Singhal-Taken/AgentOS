/**
 * "Was this helpful?" under a finished run's report. The rating and note are saved as a feedback memory item, so the
 * planner recalls them the next time a similar goal is planned. Rating again replaces the earlier rating.
 */
import { useId, useState } from 'react'
import type { RunRating } from '../../../shared/api'
import { api } from '../lib/api'
import { usePolled } from '../lib/usePolled'
import { Icon } from './ui'
import { NoticeView, useAction } from './useAction'

const MAX_NOTE = 500

export function RunFeedback({ profileId, runId }: { profileId: string; runId: string }) {
  const saved = usePolled(() => api.runRating(profileId, runId), `rating:${runId}`, () => null)
  const [note, setNote] = useState('')
  const { busy, notice, run } = useAction(saved.reload)
  const current = saved.data
  const titleId = useId()

  function rate(rating: RunRating['rating']): void {
    void run(() => api.rateRun(profileId, runId, rating, note.trim()), () => {
      setNote('')
      return { tone: 'ok', text: 'Saved to Memory. Similar goals will take it into account when they are planned.' }
    })
  }

  return (
    <section className="panel" aria-labelledby={titleId}>
      <div className="panel-body stack">
        <h2 id={titleId} className="connector-title">
          Was this helpful?
        </h2>
        {current && (
          <span className="small muted">
            You rated this run {current.rating === 'up' ? 'helpful' : 'not helpful'}
            {current.note ? `: “${current.note}”` : '.'}
          </span>
        )}
        <textarea
          className="textarea"
          aria-label="What should be different next time (optional)"
          rows={2}
          maxLength={MAX_NOTE}
          placeholder="Optional: what should be different next time?"
          value={note}
          onChange={(event) => setNote(event.target.value)}
        />
        <div className="row">
          <button
            className="btn"
            type="button"
            aria-pressed={current?.rating === 'up'}
            disabled={busy}
            onClick={() => rate('up')}
          >
            <Icon name="check" />
            Helpful
          </button>
          <button
            className="btn"
            type="button"
            aria-pressed={current?.rating === 'down'}
            disabled={busy}
            onClick={() => rate('down')}
          >
            <Icon name="x" />
            Not helpful
          </button>
        </div>
        <NoticeView notice={notice} />
      </div>
    </section>
  )
}
