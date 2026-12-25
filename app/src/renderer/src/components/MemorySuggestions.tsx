/** Items an agent suggested remembering. Planning ignores them until the profile's owner confirms them; dismissing
 * one deletes it. Auditors see the list but cannot decide (the backend refuses them too). */
import type { MemoryItem } from '../../../shared/api'
import { api } from '../lib/api'
import { formatTime } from '../lib/format'
import { MemorySource, TYPE_LABEL } from './memoryParts'
import { NoticeView, useAction } from './useAction'

interface MemorySuggestionsProps {
  suggestions: MemoryItem[]
  profileId: string
  canEdit: boolean
  onChanged: () => void
}

export function MemorySuggestions({ suggestions, profileId, canEdit, onChanged }: MemorySuggestionsProps) {
  // One action for the whole panel: a handled suggestion leaves the list, so its result is shown here instead.
  const { busy, notice, run } = useAction(onChanged)

  function confirm(item: MemoryItem): void {
    void run(() => api.confirmSuggestion(profileId, item.item_id), () => ({
      tone: 'ok',
      text: 'Confirmed. Planning can recall it from now on.'
    }))
  }

  function dismiss(item: MemoryItem): void {
    void run(() => api.dismissSuggestion(profileId, item.item_id), () => ({
      tone: 'ok',
      text: 'Dismissed. AgentOS will not remember it.'
    }))
  }

  if (suggestions.length === 0 && !notice) return null

  return (
    <section className="panel" aria-labelledby="memory-suggestions">
      <div className="panel-body stack">
        <h2 id="memory-suggestions" className="connector-title">
          Suggested by agents
        </h2>
        <p className="small muted" style={{ margin: 0 }}>
          Not used by planning yet.{' '}
          {canEdit
            ? 'Confirm the ones worth keeping, or dismiss them.'
            : 'Only the owner of this profile can confirm or dismiss them.'}
        </p>
        {suggestions.length > 0 && (
          <ul className="settings-list" aria-label="Suggestions waiting for a decision">
            {suggestions.map((item) => (
              <li key={item.item_id} className="stack" style={{ gap: 6 }}>
                <div className="row small">
                  <span className="pill st-awaiting">Suggestion · {TYPE_LABEL[item.type]}</span>
                  <MemorySource source={item.source} />
                  <span className="muted">suggested {formatTime(item.created_at)}</span>
                </div>
                <p style={{ margin: 0, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{item.content}</p>
                {canEdit && (
                  <div className="row">
                    <button
                      className="btn btn-primary"
                      type="button"
                      disabled={busy}
                      aria-label={`Confirm suggestion: ${item.content.slice(0, 80)}`}
                      onClick={() => confirm(item)}
                    >
                      Confirm
                    </button>
                    <button
                      className="btn"
                      type="button"
                      disabled={busy}
                      aria-label={`Dismiss suggestion: ${item.content.slice(0, 80)}`}
                      onClick={() => dismiss(item)}
                    >
                      Dismiss
                    </button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
        <NoticeView notice={notice} />
      </div>
    </section>
  )
}
