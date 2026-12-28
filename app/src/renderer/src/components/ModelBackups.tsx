/**
 * Backup AI models: tried in order when the chosen model cannot answer (down, rate-limited, missing key or model), so
 * one provider's trouble does not stop planning. Admins edit the list; everyone else sees it with each model's status.
 * Keys are never shown here; each backup uses its provider's key from the Keys section.
 */
import { useState, type FormEvent } from 'react'
import type { BackupModel, BackupModelStatus, SettingsData } from '../../../shared/api'
import { api } from '../lib/api'
import { Callout } from './ui'
import { NoticeView, useAction } from './useAction'

interface Props {
  data: SettingsData
  profileId: string
  onChanged: () => void
}

const ENDPOINT = 'openai_compatible'

function statusOf(item: BackupModel, statuses: BackupModelStatus[], defaults: Record<string, string>) {
  const model = item.model || defaults[item.provider] || ''
  return statuses.find((s) => s.provider === item.provider && s.model === model && s.base_url === item.base_url)
}

function StatusPill({ status }: { status: BackupModelStatus | undefined }) {
  if (!status) return <span className="pill st-pending">Not saved yet</span>
  return <span className={`pill ${status.configured ? 'st-succeeded' : 'st-failed'}`}>{status.configured ? 'Ready' : 'Not ready'}</span>
}

export function ModelBackups({ data, profileId, onChanged }: Props) {
  const { llm } = data
  const [items, setItems] = useState<BackupModel[]>(llm.saved_fallbacks ?? [])
  const { busy, notice, run } = useAction(onChanged)
  const max = llm.max_fallbacks ?? 3
  const statuses = llm.fallbacks ?? []
  const defaults = Object.fromEntries(llm.providers.map((p) => [p.id, p.default_model]))
  const skipped = llm.fallbacks_skipped ?? 0

  function update(index: number, patch: Partial<BackupModel>): void {
    setItems(items.map((item, i) => (i === index ? { ...item, ...patch } : item)))
  }

  function move(index: number, by: -1 | 1): void {
    const next = [...items]
    const [item] = next.splice(index, 1)
    next.splice(index + by, 0, item)
    setItems(next)
  }

  function add(): void {
    const provider = llm.providers.find((p) => p.id !== llm.provider)?.id ?? llm.provider
    setItems([...items, { provider, model: '', base_url: '' }])
  }

  function save(event: FormEvent): void {
    event.preventDefault()
    const models = items.map((i) => ({ provider: i.provider, model: i.model.trim(), base_url: i.provider === ENDPOINT ? i.base_url.trim() : '' }))
    void run(() => api.saveFallbacks(profileId, models), (result) => ({
      tone: result.note ? 'info' : 'ok',
      text: result.note
        ? `Saved. ${result.note}`
        : models.length
          ? 'Saved. If the chosen model cannot answer, these are tried in order.'
          : 'Saved. No backup models.'
    }))
  }

  return (
    <div className="stack" style={{ gap: 8 }}>
      <h3 id="settings-backups" className="connector-title" style={{ fontSize: 'inherit' }}>
        Backup models
      </h3>
      <p className="small muted" style={{ margin: 0 }}>
        If the chosen model is down, rate-limited or missing its key, AgentOS asks these in order, so your goals keep
        going. While a model on this computer is chosen, only backups on this computer are used.
      </p>
      {skipped > 0 && (
        <Callout tone="info">
          <span className="small">
            {skipped === 1 ? '1 saved cloud backup is' : `${skipped} saved cloud backups are`} not used while a model on
            this computer is chosen, so goals stay on this device.
          </span>
        </Callout>
      )}
      {!data.can_edit &&
        (items.length === 0 ? (
          <span className="small muted">No backup models.</span>
        ) : (
          <ol className="stack" style={{ gap: 6, margin: 0 }} aria-label="Backup models">
            {items.map((item, index) => {
              const status = statusOf(item, statuses, defaults)
              return (
                <li key={`${item.provider}-${item.model}-${index}`} className="row">
                  <StatusPill status={status} />
                  <span className="mono small">
                    {status?.label ?? item.provider} · {item.model || defaults[item.provider] || 'no model'}
                  </span>
                </li>
              )
            })}
          </ol>
        ))}
      {data.can_edit && (
        <form className="stack" style={{ gap: 8 }} onSubmit={save} aria-labelledby="settings-backups">
          {items.length === 0 && <span className="small muted">No backup models yet.</span>}
          {items.map((item, index) => {
            const n = index + 1
            const status = statusOf(item, statuses, defaults)
            return (
              <fieldset key={index} className="stack" style={{ gap: 6, border: 0, padding: 0, margin: 0 }}>
                <legend className="small">Backup {n}</legend>
                <div className="row" style={{ flexWrap: 'wrap', gap: 6 }}>
                  <select
                    className="input"
                    aria-label={`Backup ${n} provider`}
                    value={item.provider}
                    onChange={(e) => update(index, { provider: e.target.value, model: '', base_url: '' })}
                  >
                    {llm.providers.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.label}
                      </option>
                    ))}
                  </select>
                  <input
                    className="input mono"
                    aria-label={`Backup ${n} model`}
                    value={item.model}
                    placeholder={defaults[item.provider] || 'model ID'}
                    onChange={(e) => update(index, { model: e.target.value })}
                  />
                  <StatusPill status={status} />
                </div>
                {item.provider === ENDPOINT && (
                  <input
                    className="input mono"
                    aria-label={`Backup ${n} endpoint`}
                    value={item.base_url}
                    placeholder="https://api.example.com/v1"
                    onChange={(e) => update(index, { base_url: e.target.value })}
                  />
                )}
                {status && !status.configured && status.problem && <span className="small">{status.problem}</span>}
                <div className="row" style={{ gap: 6 }}>
                  <button className="btn" type="button" disabled={busy || index === 0} aria-label={`Move backup ${n} up`} onClick={() => move(index, -1)}>
                    Up
                  </button>
                  <button
                    className="btn"
                    type="button"
                    disabled={busy || index === items.length - 1}
                    aria-label={`Move backup ${n} down`}
                    onClick={() => move(index, 1)}
                  >
                    Down
                  </button>
                  <button
                    className="btn"
                    type="button"
                    disabled={busy}
                    aria-label={`Remove backup ${n}`}
                    onClick={() => setItems(items.filter((_, i) => i !== index))}
                  >
                    Remove
                  </button>
                </div>
              </fieldset>
            )
          })}
          <div className="row">
            <button className="btn" type="button" disabled={busy || items.length >= max} onClick={add}>
              Add backup
            </button>
            <button className="btn btn-primary" type="submit" disabled={busy}>
              Save backups
            </button>
          </div>
        </form>
      )}
      <NoticeView notice={notice} />
    </div>
  )
}
