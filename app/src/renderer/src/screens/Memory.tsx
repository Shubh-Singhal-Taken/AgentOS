/**
 * Memory (SCR-06): what AgentOS remembers for the current profile: preferences, project and team facts, run history
 * and feedback. Each new goal recalls the items that share its words, and the plan says which it used. Agents'
 * suggestions wait for the owner's confirmation; each item keeps its earlier versions and the runs that used it; the
 * team directory says who is who. Only this profile sees its items; the audit log records changes but never their text.
 */
import { useState, type FormEvent } from 'react'
import type { MemoryItem, MemoryType, Profile } from '../../../shared/api'
import { MemoryDetailToggles, MemoryHistory, MemoryUsageList, type MemoryDetail } from '../components/MemoryHistory'
import { MemorySuggestions } from '../components/MemorySuggestions'
import { MEMORY_TYPES as TYPES, MemorySource as Source, TYPE_LABEL } from '../components/memoryParts'
import { TeamDirectory } from '../components/TeamDirectory'
import { Callout } from '../components/ui'
import { NoticeView, useAction } from '../components/useAction'
import { api } from '../lib/api'
import { formatTime } from '../lib/format'
import { usePolled } from '../lib/usePolled'

const MAX_CONTENT = 2000

function TypeSelect({ id, value, onChange }: { id: string; value: MemoryType; onChange: (type: MemoryType) => void }) {
  return (
    <select id={id} className="input" value={value} onChange={(event) => onChange(event.target.value as MemoryType)}>
      {TYPES.map((t) => (
        <option key={t.type} value={t.type}>
          {t.label}
        </option>
      ))}
    </select>
  )
}

interface ItemRowProps {
  item: MemoryItem
  profileId: string
  canEdit: boolean
  onChanged: () => void
}

function ItemRow({ item, profileId, canEdit, onChanged }: ItemRowProps) {
  const [editing, setEditing] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [type, setType] = useState<MemoryType>(item.type)
  const [content, setContent] = useState(item.content)
  const [detail, setDetail] = useState<MemoryDetail | null>(null)
  const { busy, notice, run } = useAction(onChanged)

  function startEditing(): void {
    setType(item.type) // the item may have changed (for example by a restore) since this row first rendered
    setContent(item.content)
    setEditing(true)
  }

  function save(event: FormEvent): void {
    event.preventDefault()
    void run(() => api.editMemory(profileId, item.item_id, type, content.trim()), () => {
      setEditing(false)
      return { tone: 'ok', text: 'Saved.' }
    })
  }

  return (
    <li className="stack" style={{ gap: 6 }}>
      <div className="row small">
        <span className="pill st-pending">{TYPE_LABEL[item.type]}</span>
        <Source source={item.source} />
        <span className="muted">updated {formatTime(item.updated_at)}</span>
      </div>
      {editing ? (
        <form className="stack" style={{ gap: 6 }} onSubmit={save}>
          <TypeSelect id={`type-${item.item_id}`} value={type} onChange={setType} />
          <textarea
            className="textarea"
            aria-label="Remembered text"
            rows={3}
            maxLength={MAX_CONTENT}
            value={content}
            onChange={(event) => setContent(event.target.value)}
          />
          <div className="row">
            <button className="btn btn-primary" type="submit" disabled={busy || !content.trim()}>
              Save
            </button>
            <button className="btn" type="button" onClick={() => setEditing(false)}>
              Cancel
            </button>
          </div>
        </form>
      ) : (
        <p style={{ margin: 0, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{item.content}</p>
      )}
      {!editing && (
        <div className="row">
          {canEdit && (
            <button className="btn" type="button" disabled={busy} onClick={startEditing}>
              Edit
            </button>
          )}
          {canEdit && confirming ? (
            <>
              <span className="small">Forget this item?</span>
              <button className="btn" type="button" onClick={() => setConfirming(false)}>
                Keep
              </button>
              <button
                className="btn btn-danger"
                type="button"
                disabled={busy}
                onClick={() => void run(() => api.deleteMemory(profileId, item.item_id), () => null)}
              >
                Forget
              </button>
            </>
          ) : canEdit ? (
            <button className="btn" type="button" onClick={() => setConfirming(true)}>
              Forget…
            </button>
          ) : null}
          <MemoryDetailToggles
            itemId={item.item_id}
            open={detail}
            onToggle={(next) => setDetail(detail === next ? null : next)}
          />
        </div>
      )}
      <NoticeView notice={notice} />
      {!editing && detail === 'history' && (
        <MemoryHistory itemId={item.item_id} profileId={profileId} canEdit={canEdit} onChanged={onChanged} />
      )}
      {!editing && detail === 'usage' && <MemoryUsageList itemId={item.item_id} profileId={profileId} />}
    </li>
  )
}

function AddForm({ profileId, onChanged }: { profileId: string; onChanged: () => void }) {
  const [type, setType] = useState<MemoryType>('preference')
  const [content, setContent] = useState('')
  const { busy, notice, run } = useAction(onChanged)
  const hint = TYPES.find((t) => t.type === type)?.hint

  function add(event: FormEvent): void {
    event.preventDefault()
    void run(() => api.addMemory(profileId, type, content.trim()), () => {
      setContent('')
      return { tone: 'ok', text: 'Remembered. Goals that mention these words will recall it.' }
    })
  }

  return (
    <form className="panel" onSubmit={add} aria-labelledby="memory-add">
      <div className="panel-body stack">
        <h2 id="memory-add" className="connector-title">
          Remember something
        </h2>
        <div className="row">
          <TypeSelect id="memory-new-type" value={type} onChange={setType} />
          <span className="small muted">{hint}</span>
        </div>
        <textarea
          className="textarea"
          aria-label="What AgentOS should remember"
          rows={3}
          maxLength={MAX_CONTENT}
          placeholder="Alex prefers Atlas meetings in the morning, before 11:00."
          value={content}
          onChange={(event) => setContent(event.target.value)}
        />
        <div className="row">
          <button className="btn btn-primary" type="submit" disabled={busy || !content.trim()}>
            Remember
          </button>
          <span className="small muted num">
            {content.length} / {MAX_CONTENT}
          </span>
        </div>
        <NoticeView notice={notice} />
      </div>
    </form>
  )
}

export function Memory({ profile }: { profile: Profile }) {
  const [draft, setDraft] = useState('')
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState<MemoryType | ''>('')
  const memory = usePolled(
    () => api.memory(profile.profile_id, filter || null, query),
    `memory:${profile.profile_id}:${filter}:${query}`,
    () => null
  )
  const items = memory.data?.items ?? []
  const suggestions = memory.data?.suggestions ?? []
  const canEdit = profile.role !== 'auditor' // Auditors are read-only; the backend refuses their changes too

  function search(event: FormEvent): void {
    event.preventDefault()
    setQuery(draft.trim())
  }

  return (
    <>
      <div className="screen-head">
        <div>
          <h1 className="screen-title">Memory</h1>
          <p className="screen-sub" style={{ margin: 0 }}>
            What AgentOS remembers for {profile.display_name}. Planning recalls relevant items. Only
            this profile sees them.
          </p>
        </div>
      </div>
      {canEdit ? (
        <AddForm profileId={profile.profile_id} onChanged={memory.reload} />
      ) : (
        <Callout tone="info">Auditors can read memory but not change it.</Callout>
      )}
      <MemorySuggestions
        suggestions={suggestions}
        profileId={profile.profile_id}
        canEdit={canEdit}
        onChanged={memory.reload}
      />
      <form className="row" onSubmit={search} role="search">
        <input
          className="input"
          style={{ flex: 1, minWidth: 200 }}
          aria-label="Search remembered items"
          placeholder="Search memories"
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
        />
        <select
          className="input"
          aria-label="Type of item"
          value={filter}
          onChange={(event) => setFilter(event.target.value as MemoryType | '')}
        >
          <option value="">All types</option>
          {TYPES.map((t) => (
            <option key={t.type} value={t.type}>
              {t.label}
            </option>
          ))}
        </select>
        <button className="btn" type="submit">
          Search
        </button>
        {query && (
          <button
            className="btn"
            type="button"
            onClick={() => {
              setDraft('')
              setQuery('')
            }}
          >
            Clear
          </button>
        )}
      </form>
      {memory.error && (
        <Callout tone="danger" role="alert">
          {memory.error}
        </Callout>
      )}
      {!memory.loading && !memory.error && items.length === 0 && (
        <p className="small muted">
          {query ? `Nothing remembered matches “${query}”.` : 'Nothing remembered yet. Add a fact above, or end a goal with “and remember …”.'}
        </p>
      )}
      {memory.data?.search_mode && <p className="small muted">
        {memory.data.search_mode === 'hybrid' ? 'Matched by meaning and keywords.' : 'Matched by keywords.'}
      </p>}
      {items.length > 0 && (
        <section className="panel" aria-label="Remembered items">
          <div className="panel-body">
            <ul className="settings-list">
              {/* Keyed by ID only: a row stays mounted across edits and restores, keeping its open panel and result. */}
              {items.map((item) => (
                <ItemRow
                  key={item.item_id}
                  item={item}
                  profileId={profile.profile_id}
                  canEdit={canEdit}
                  onChanged={memory.reload}
                />
              ))}
            </ul>
          </div>
        </section>
      )}
      <TeamDirectory profileId={profile.profile_id} canEdit={canEdit} />
    </>
  )
}
