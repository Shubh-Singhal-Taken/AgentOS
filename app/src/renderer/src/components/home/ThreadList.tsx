/** Recent Home conversations, newest first, with a button to start a new one. Each opens at #home/<thread id>. */
import type { Thread } from '../../../../shared/api'
import { Icon } from '../ui'

interface ThreadListProps {
  threads: Thread[] | null
  error: string | null
  activeId: string | null
  canStart: boolean
  onNew: () => void
}

/** Only conversations started on Home (the overlay keeps its own), most recently active first. */
export function homeThreads(threads: ReadonlyArray<Thread>): Thread[] {
  return threads
    .filter((t) => t.surface === 'home')
    .sort((a, b) => b.last_active_at.localeCompare(a.last_active_at))
}

/** "14:05" today, "24 Dec" before that. */
function lastActive(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  return date.toDateString() === new Date().toDateString()
    ? date.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })
    : date.toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
}

export function ThreadList({ threads, error, activeId, canStart, onNew }: ThreadListProps) {
  const shown = homeThreads(threads ?? [])
  return (
    <nav className="home-threads" aria-label="Conversations">
      {canStart && (
        <button className="btn home-new" type="button" onClick={onNew}>
          <Icon name="plus" />
          New conversation
        </button>
      )}
      <h2 className="label home-threads-title">Recent</h2>
      {error && <p className="small muted">{error}</p>}
      {threads === null && !error && <div className="skeleton w80" aria-hidden="true" />}
      {threads !== null && shown.length === 0 && <p className="small muted">Your conversations will appear here.</p>}
      <ul className="home-thread-list">
        {shown.map((thread) => (
          <li key={thread.thread_id}>
            <a
              className="home-thread"
              href={`#home/${thread.thread_id}`}
              aria-current={thread.thread_id === activeId ? 'page' : undefined}
            >
              <span className="home-thread-title truncate">{thread.title ?? 'Untitled conversation'}</span>
              <span className="home-thread-meta small muted num">{lastActive(thread.last_active_at)}</span>
            </a>
          </li>
        ))}
      </ul>
    </nav>
  )
}
