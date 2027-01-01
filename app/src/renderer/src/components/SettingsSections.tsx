/**
 * Settings & Governance: the AI model and the keys. Key values are typed into password fields, sent once to the
 * backend (which stores them in Windows Credential Manager) and never shown again; only their source is displayed.
 */
import { useState, type FormEvent, type ReactNode } from 'react'
import type { KeyStatus, SettingsData } from '../../../shared/api'
import { api } from '../lib/api'
import { ModelList } from './ModelList'
import { Callout } from './ui'
import { NoticeView, useAction } from './useAction'

const MIN_KEY_LENGTH = 8

export interface SectionProps {
  data: SettingsData
  profileId: string
  onChanged: () => void
}

export function Section({ id, title, intro, children }: { id: string; title: string; intro?: ReactNode; children: ReactNode }) {
  return (
    <section className="panel" aria-labelledby={id}>
      <div className="panel-body stack">
        <div className="stack" style={{ gap: 2 }}>
          <h2 id={id} className="connector-title">
            {title}
          </h2>
          {intro && (
            <p className="small muted" style={{ margin: 0 }}>
              {intro}
            </p>
          )}
        </div>
        {children}
      </div>
    </section>
  )
}

export function ModelSection({ data, profileId, onChanged }: SectionProps) {
  return (
    <Section
      id="settings-model"
      title="AI models"
      intro="AgentOS asks these models in order. When one is down, rate-limited or missing its key, the next one answers, so your goals keep going. Move a model up to try it sooner. If a model on this computer is first, only models on this computer are used after it."
    >
      {data.llm.privacy_note && (
        <Callout tone="info">
          <span className="small">{data.llm.privacy_note}</span>
        </Callout>
      )}
      <ModelList data={data} profileId={profileId} onChanged={onChanged} />
    </Section>
  )
}

const SOURCE_TEXT: Record<'stored' | 'env', string> = {
  stored: 'Saved in Windows Credential Manager',
  env: 'From backend/.env'
}

function KeyRow({ entry, canEdit, profileId, onChanged }: { entry: KeyStatus; canEdit: boolean; profileId: string; onChanged: () => void }) {
  const [value, setValue] = useState('')
  const { busy, notice, run } = useAction(onChanged)

  function save(event: FormEvent): void {
    event.preventDefault()
    const typed = value.trim()
    setValue('')
    void run(() => api.saveKey(profileId, entry.name, typed), () => ({ tone: 'ok', text: `${entry.name} saved.` }))
  }

  return (
    <li className="stack" style={{ gap: 6 }}>
      <div className="row">
        <span className="stack" style={{ gap: 0, minWidth: 0, flex: 1 }}>
          <span className="mono">{entry.name}</span>
          <span className="small muted">{entry.purpose}</span>
        </span>
        <span className={`pill ${entry.source ? 'st-succeeded' : 'st-pending'}`}>
          {entry.source ? SOURCE_TEXT[entry.source] : 'Not set'}
        </span>
      </div>
      {canEdit && (
        <form className="row" onSubmit={save}>
          <input
            className="input mono"
            style={{ flex: 1, minWidth: 200 }}
            type="password"
            autoComplete="off"
            spellCheck={false}
            aria-label={`New value for ${entry.name}`}
            placeholder={entry.source ? 'Paste a new key to replace it' : 'Paste the key'}
            value={value}
            onChange={(e) => setValue(e.target.value)}
          />
          <button className="btn btn-primary" type="submit" disabled={busy || value.trim().length < MIN_KEY_LENGTH}>
            Save
          </button>
          {entry.source === 'stored' && (
            <button
              className="btn"
              type="button"
              disabled={busy}
              onClick={() =>
                void run(() => api.removeKey(profileId, entry.name), (data) => ({
                  tone: data.note ? 'info' : 'ok',
                  text: data.note ?? `${entry.name} removed from this PC.`
                }))
              }
            >
              Remove
            </button>
          )}
        </form>
      )}
      <NoticeView notice={notice} />
    </li>
  )
}

export function KeysSection({ data, profileId, onChanged }: SectionProps) {
  return (
    <Section
      id="settings-keys"
      title="Keys"
      intro="Stored in Windows Credential Manager and never shown again. Bot tokens and the Google sign-in are in Integrations."
    >
      <ul className="settings-list">
        {data.keys.map((entry) => (
          <KeyRow key={entry.name} entry={entry} canEdit={data.can_edit} profileId={profileId} onChanged={onChanged} />
        ))}
      </ul>
    </Section>
  )
}
