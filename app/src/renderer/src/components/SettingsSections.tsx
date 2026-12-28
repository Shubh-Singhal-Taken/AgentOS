/**
 * Settings & Governance: the AI model and the keys. Key values are typed into password fields, sent once to the
 * backend (which stores them in Windows Credential Manager) and never shown again; only their source is displayed.
 */
import { useState, type FormEvent, type ReactNode } from 'react'
import type { KeyStatus, SettingsData } from '../../../shared/api'
import { api } from '../lib/api'
import { ModelBackups } from './ModelBackups'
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
  const { llm } = data
  const [provider, setProvider] = useState(llm.saved?.provider ?? llm.provider)
  const [model, setModel] = useState(llm.saved?.model ?? llm.model)
  const [baseUrl, setBaseUrl] = useState(llm.saved?.base_url ?? llm.base_url)
  const [folder, setFolder] = useState(llm.models_folder)
  const { busy, notice, run } = useAction(onChanged)
  const option = llm.providers.find((p) => p.id === provider)

  function save(event: FormEvent): void {
    event.preventDefault()
    void run(() => api.saveLlm(profileId, { provider, model: model.trim(), base_url: baseUrl.trim(),
      models_folder: provider === 'ollama' ? folder.trim() : undefined }), (data) => ({
      tone: data.note ? 'info' : 'ok',
      text: data.note ? `Saved. ${data.note}` : 'Saved. The next plan uses this model.'
    }))
  }

  return (
    <Section
      id="settings-model"
      title="AI model"
      intro={llm.saved ? 'Chosen here (replaces backend/.env).' : 'From backend/.env. Choose one here to replace it.'}
    >
      <div className="row">
        <span className={`pill ${llm.configured ? 'st-succeeded' : 'st-failed'}`}>
          {!llm.configured ? 'Not ready' : llm.primary_ready === false ? 'Ready (backup)' : 'Ready'}
        </span>
        <span className="mono small">
          {llm.label} · {llm.model || 'no model'}
        </span>
      </div>
      {llm.problem && <span className="small">{llm.problem}</span>}
      {llm.drive_notice && <Callout tone="warn">{llm.drive_notice}</Callout>}
      {llm.privacy_note && (
        <Callout tone="info">
          <span className="small">{llm.privacy_note}</span>
        </Callout>
      )}
      {data.can_edit && (
        <form className="stack" style={{ gap: 8 }} onSubmit={save}>
          <label className="small" htmlFor="llm-provider">
            Provider
          </label>
          <select id="llm-provider" className="input" value={provider} onChange={(e) => setProvider(e.target.value)}>
            {llm.providers.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
          <label className="small" htmlFor="llm-model">
            Model
          </label>
          <input
            id="llm-model"
            className="input mono"
            value={model}
            placeholder={option?.default_model || 'model ID, for example deepseek/deepseek-v4.1-flash'}
            onChange={(e) => setModel(e.target.value)}
          />
          {provider === 'openai_compatible' && (
            <>
              <label className="small" htmlFor="llm-endpoint">
                Endpoint (base URL)
              </label>
              <input
                id="llm-endpoint"
                className="input mono"
                value={baseUrl}
                placeholder="https://api.tokenrouter.com/v1"
                onChange={(e) => setBaseUrl(e.target.value)}
              />
            </>
          )}
          {option?.key_name && <span className="small muted">Key: {option.key_name}. Add it under Keys below.</span>}
          {provider === 'ollama' && <>
            <label className="small" htmlFor="ollama-models">Ollama models folder (optional)</label>
            <input className="input mono" id="ollama-models" value={folder} onChange={e => setFolder(e.target.value)} />
            <span className="small muted">Choose the drive folder containing your installed models. If you switch from a cloud provider, AgentOS uses that provider when this drive is unplugged.</span>
          </>}
          <div className="row">
            <button className="btn btn-primary" type="submit" disabled={busy}>
              Save model
            </button>
            {llm.saved && (
              <button
                className="btn"
                type="button"
                disabled={busy}
                onClick={() =>
                  void run(() => api.resetLlm(profileId), (data) => {
                    const current = data.settings.llm
                    setProvider(current.provider)
                    setModel(current.model)
                    setBaseUrl(current.base_url)
                    return { tone: 'ok', text: 'Back to the model in backend/.env.' }
                  })
                }
              >
                Use backend/.env instead
              </button>
            )}
          </div>
        </form>
      )}
      <NoticeView notice={notice} />
      <ModelBackups data={data} profileId={profileId} onChanged={onChanged} />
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
