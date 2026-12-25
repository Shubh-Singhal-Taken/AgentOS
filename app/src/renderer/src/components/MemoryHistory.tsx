/** Per-item details on the Memory screen: earlier versions (with Restore for the owner) and the runs whose planning
 * recalled the item. Each panel loads when it is opened. */
import type { MemoryVersion } from '../../../shared/api'
import { api } from '../lib/api'
import { formatTime, shortId } from '../lib/format'
import { usePolled } from '../lib/usePolled'
import { TYPE_LABEL } from './memoryParts'
import { Callout } from './ui'
import { NoticeView, useAction } from './useAction'

export type MemoryDetail = 'history' | 'usage'

const CHANGE_LABEL: Record<MemoryVersion['change'], string> = {
  updated: 'Replaced by an edit',
  restored: 'Replaced by a restore'
}

interface ToggleProps {
  itemId: string
  open: MemoryDetail | null
  onToggle: (detail: MemoryDetail) => void
}

export const detailId = (detail: MemoryDetail, itemId: string): string => `memory-${detail}-${itemId}`

/** The History and Used in buttons; each says whether its panel is open. */
export function MemoryDetailToggles({ itemId, open, onToggle }: ToggleProps) {
  return (
    <>
      <button
        className="btn"
        type="button"
        aria-expanded={open === 'history'}
        aria-controls={open === 'history' ? detailId('history', itemId) : undefined}
        onClick={() => onToggle('history')}
      >
        History
      </button>
      <button
        className="btn"
        type="button"
        aria-expanded={open === 'usage'}
        aria-controls={open === 'usage' ? detailId('usage', itemId) : undefined}
        onClick={() => onToggle('usage')}
      >
        Used in
      </button>
    </>
  )
}

function newestFirst(versions: MemoryVersion[]): MemoryVersion[] {
  return [...versions].sort((a, b) => Date.parse(b.saved_at) - Date.parse(a.saved_at))
}

interface HistoryProps {
  itemId: string
  profileId: string
  canEdit: boolean
  onChanged: () => void
}

export function MemoryHistory({ itemId, profileId, canEdit, onChanged }: HistoryProps) {
  const history = usePolled(
    () => api.memoryHistory(profileId, itemId),
    `memory-history:${profileId}:${itemId}`,
    () => null
  )
  const { busy, notice, run } = useAction(() => {
    history.reload()
    onChanged()
  })
  const versions = newestFirst(history.data?.versions ?? [])

  function restore(version: MemoryVersion): void {
    void run(() => api.restoreMemory(profileId, itemId, version.version_id), () => ({
      tone: 'ok',
      text: 'Restored. The text it replaced is kept as an earlier version.'
    }))
  }

  return (
    <section id={detailId('history', itemId)} className="stack" style={{ gap: 6 }} aria-label="Earlier versions">
      <span className="label">Earlier versions</span>
      {history.loading && (
        <p className="small muted" role="status" style={{ margin: 0 }}>
          Loading earlier versions…
        </p>
      )}
      {history.error && (
        <Callout tone="danger" role="alert">
          {history.error}
        </Callout>
      )}
      {!history.loading && !history.error && versions.length === 0 && (
        <p className="small muted" style={{ margin: 0 }}>
          No earlier versions.
        </p>
      )}
      {versions.length > 0 && (
        <ol className="settings-list">
          {versions.map((version) => (
            <li key={version.version_id} className="stack" style={{ gap: 4 }}>
              <div className="row small">
                <span className="pill st-pending">{CHANGE_LABEL[version.change]}</span>
                <span className="muted">
                  {TYPE_LABEL[version.type]} · saved {formatTime(version.saved_at)}
                </span>
              </div>
              <p style={{ margin: 0, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{version.content}</p>
              {canEdit && (
                <div className="row">
                  <button
                    className="btn"
                    type="button"
                    disabled={busy}
                    aria-label={`Restore the version saved ${formatTime(version.saved_at)}`}
                    onClick={() => restore(version)}
                  >
                    Restore
                  </button>
                </div>
              )}
            </li>
          ))}
        </ol>
      )}
      <NoticeView notice={notice} />
    </section>
  )
}

const statusText = (status: string | null): string =>
  status ? status.charAt(0) + status.slice(1).toLowerCase().replace(/_/g, ' ') : 'Deleted run'

export function MemoryUsageList({ itemId, profileId }: { itemId: string; profileId: string }) {
  const usage = usePolled(() => api.memoryUsage(profileId, itemId), `memory-usage:${profileId}:${itemId}`, () => null)
  const runs = usage.data ?? []

  return (
    <section id={detailId('usage', itemId)} className="stack" style={{ gap: 6 }} aria-label="Runs that used this item">
      <span className="label">Used in</span>
      {usage.loading && (
        <p className="small muted" role="status" style={{ margin: 0 }}>
          Loading runs…
        </p>
      )}
      {usage.error && (
        <Callout tone="danger" role="alert">
          {usage.error}
        </Callout>
      )}
      {!usage.loading && !usage.error && runs.length === 0 && (
        <p className="small muted" style={{ margin: 0 }}>
          No plan has used this item yet.
        </p>
      )}
      {runs.length > 0 && (
        <ul className="settings-list">
          {runs.map((use) => (
            <li key={`${use.run_id}:${use.used_at}`} className="row small">
              <a className="cell-link" href={`#workspace/${use.run_id}`}>
                {use.goal_text || `Run ${shortId(use.run_id)}`}
              </a>
              <span className="pill st-pending">{statusText(use.status)}</span>
              <span className="muted">used {formatTime(use.used_at)}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
