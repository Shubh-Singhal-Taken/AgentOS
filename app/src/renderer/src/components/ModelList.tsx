/**
 * AI models: one ordered list. AgentOS asks the first model that can answer; when one is down, rate-limited or missing
 * its key, the next one in the list answers, so goals keep going. No model is "main" or "backup": the order is the
 * only priority, and Admins change it with Up and Down. Keys are never shown here; each model uses its provider's
 * key from the Keys section.
 */
import { useState, type FormEvent } from 'react'
import type { BackupModel, ModelStatus, SettingsData } from '../../../shared/api'
import { api } from '../lib/api'
import { Callout } from './ui'
import { NoticeView, useAction } from './useAction'

interface Props {
  data: SettingsData
  profileId: string
  onChanged: () => void
}

const ENDPOINT = 'openai_compatible'
const OLLAMA = 'ollama'
const LIST_NAME = 'AI models, in the order they are tried'

type Defaults = Record<string, string>

function sameModel(item: BackupModel, status: ModelStatus, defaults: Defaults): boolean {
  const model = item.model || defaults[item.provider] || ''
  return status.provider === item.provider && status.model === model && status.base_url === item.base_url
}

function statusAt(index: number, item: BackupModel, statuses: ModelStatus[], defaults: Defaults): ModelStatus | undefined {
  const inPlace = statuses[index]
  return inPlace && sameModel(item, inPlace, defaults) ? inPlace : undefined
}

function StatusPill({ status }: { status: ModelStatus | undefined }) {
  if (!status) return <span className="pill st-pending">Not saved yet</span>
  if (status.skipped) return <span className="pill st-pending">Not used</span>
  return <span className={`pill ${status.configured ? 'st-succeeded' : 'st-failed'}`}>{status.configured ? 'Ready' : 'Not ready'}</span>
}

function initialModels(llm: SettingsData['llm']): BackupModel[] {
  if (llm.saved_models?.length) return llm.saved_models
  return [{ provider: llm.provider, model: llm.model, base_url: llm.base_url }]
}

function Summary({ llm }: { llm: SettingsData['llm'] }) {
  const statuses = llm.models ?? []
  const usable = statuses.filter((s) => s.configured && !s.skipped)
  const first = usable[0]
  return (
    <div className="row" style={{ flexWrap: 'wrap', gap: 8 }}>
      <span className={`pill ${llm.configured ? 'st-succeeded' : 'st-failed'}`}>{llm.configured ? 'Ready' : 'Not ready'}</span>
      {statuses.length > 0 && (
        <span className="small">
          {usable.length} of {statuses.length} models ready
        </span>
      )}
      {first && (
        <span className="mono small">
          Answering first: {first.label} · {first.model}
        </span>
      )}
    </div>
  )
}

function ReadOnlyList({ items, statuses, defaults }: { items: BackupModel[]; statuses: ModelStatus[]; defaults: Defaults }) {
  return (
    <ol className="stack" style={{ gap: 6, margin: 0 }} aria-label={LIST_NAME}>
      {items.map((item, index) => {
        const status = statusAt(index, item, statuses, defaults)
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
  )
}

export function ModelList({ data, profileId, onChanged }: Props) {
  const { llm } = data
  const [items, setItems] = useState<BackupModel[]>(() => initialModels(llm))
  const [folder, setFolder] = useState(llm.models_folder)
  const { busy, notice, run } = useAction(onChanged)
  const max = llm.max_models ?? 4
  const statuses = llm.models ?? []
  const defaults: Defaults = Object.fromEntries(llm.providers.map((p) => [p.id, p.default_model]))
  const keyNames = Object.fromEntries(llm.providers.map((p) => [p.id, p.key_name]))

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
    const used = new Set(items.map((i) => i.provider))
    const provider = llm.providers.find((p) => !used.has(p.id))?.id ?? llm.providers[0]?.id ?? ''
    setItems([...items, { provider, model: '', base_url: '' }])
  }

  function save(event: FormEvent): void {
    event.preventDefault()
    const models = items.map((i) => ({ provider: i.provider, model: i.model.trim(), base_url: i.provider === ENDPOINT ? i.base_url.trim() : '' }))
    const modelsFolder = models[0]?.provider === OLLAMA ? folder.trim() : undefined
    void run(() => api.saveModels(profileId, models, modelsFolder), (result) => ({
      tone: result.note ? 'info' : 'ok',
      text: result.note ? `Saved. ${result.note}` : 'Saved. The models are tried in this order, each when the ones above it cannot answer.'
    }))
  }

  function reset(): void {
    void run(() => api.resetLlm(profileId), (result) => {
      setItems(initialModels(result.settings.llm))
      return { tone: 'ok', text: 'Model 1 is back to the model in backend/.env.' }
    })
  }

  return (
    <div className="stack" style={{ gap: 8 }}>
      <Summary llm={llm} />
      {llm.drive_notice && <Callout tone="warn">{llm.drive_notice}</Callout>}
      {!data.can_edit && <ReadOnlyList items={items} statuses={statuses} defaults={defaults} />}
      {data.can_edit && (
        <form className="stack" style={{ gap: 12 }} onSubmit={save} aria-label={LIST_NAME}>
          {items.map((item, index) => {
            const n = index + 1
            const status = statusAt(index, item, statuses, defaults)
            const keyName = keyNames[item.provider]
            return (
              <fieldset key={index} className="stack" style={{ gap: 6, border: 0, padding: 0, margin: 0 }}>
                <legend className="small">Model {n}</legend>
                <div className="row" style={{ flexWrap: 'wrap', gap: 6 }}>
                  <select
                    className="input"
                    aria-label={`Model ${n} provider`}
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
                    aria-label={`Model ${n} model`}
                    value={item.model}
                    placeholder={defaults[item.provider] || 'model ID'}
                    onChange={(e) => update(index, { model: e.target.value })}
                  />
                  <StatusPill status={status} />
                </div>
                {item.provider === ENDPOINT && (
                  <input
                    className="input mono"
                    aria-label={`Model ${n} endpoint`}
                    value={item.base_url}
                    placeholder="https://api.example.com/v1"
                    onChange={(e) => update(index, { base_url: e.target.value })}
                  />
                )}
                {status?.skipped && (
                  <span className="small muted">Not used: a model on this computer is first, so goals stay on this device.</span>
                )}
                {status && !status.configured && status.problem && <span className="small">{status.problem}</span>}
                {!status && keyName && <span className="small muted">Uses {keyName} from Keys below.</span>}
                <div className="row" style={{ gap: 6 }}>
                  <button className="btn" type="button" disabled={busy || index === 0} aria-label={`Move model ${n} up`} onClick={() => move(index, -1)}>
                    Up
                  </button>
                  <button
                    className="btn"
                    type="button"
                    disabled={busy || index === items.length - 1}
                    aria-label={`Move model ${n} down`}
                    onClick={() => move(index, 1)}
                  >
                    Down
                  </button>
                  <button
                    className="btn"
                    type="button"
                    disabled={busy || items.length === 1}
                    aria-label={`Remove model ${n}`}
                    onClick={() => setItems(items.filter((_, i) => i !== index))}
                  >
                    Remove
                  </button>
                </div>
              </fieldset>
            )
          })}
          {items[0]?.provider === OLLAMA && (
            <>
              <label className="small" htmlFor="ollama-models">
                Ollama models folder (optional)
              </label>
              <input className="input mono" id="ollama-models" value={folder} onChange={(e) => setFolder(e.target.value)} />
              <span className="small muted">
                The drive folder with your installed models. If that drive is unplugged, AgentOS uses the cloud model you had
                before.
              </span>
            </>
          )}
          <div className="row" style={{ flexWrap: 'wrap', gap: 6 }}>
            <button className="btn" type="button" disabled={busy || items.length >= max} onClick={add}>
              Add model
            </button>
            <button className="btn btn-primary" type="submit" disabled={busy}>
              Save models
            </button>
            {llm.saved && (
              <button className="btn" type="button" disabled={busy} onClick={reset}>
                Use backend/.env for model 1
              </button>
            )}
          </div>
        </form>
      )}
      <NoticeView notice={notice} />
    </div>
  )
}
