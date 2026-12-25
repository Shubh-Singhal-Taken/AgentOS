/** The exact payload of an approval request, and the editor that turns it into a new request. */
import { useState, type FormEvent } from 'react'
import { Callout } from './ui'

const LONG_TEXT = 80

function asText(value: unknown): string {
  return typeof value === 'string' ? value : JSON.stringify(value, null, 2)
}

export function PayloadView({ args }: { args: Record<string, unknown> }) {
  return (
    <dl className="payload">
      {Object.entries(args).map(([key, value]) => {
        const text = Array.isArray(value) && value.every((v) => typeof v === 'string') ? value.join(', ') : asText(value)
        const isBlock = text.includes('\n') || text.length > LONG_TEXT
        return (
          <div key={key} className="payload-row">
            <dt className="mono">{key}</dt>
            <dd>{isBlock ? <pre className="output">{text}</pre> : <span className="payload-value">{text}</span>}</dd>
          </div>
        )
      })}
    </dl>
  )
}

interface ArgEditorProps {
  args: Record<string, unknown>
  busy: boolean
  onSave: (edited: Record<string, unknown>) => void
  onCancel: () => void
}

export function ArgEditor({ args, busy, onSave, onCancel }: ArgEditorProps) {
  const [fields, setFields] = useState<Record<string, string>>(() =>
    Object.fromEntries(Object.entries(args).map(([k, v]) => [k, asText(v)]))
  )
  const [error, setError] = useState<string | null>(null)

  function handleSubmit(event: FormEvent): void {
    event.preventDefault()
    const edited: Record<string, unknown> = {}
    for (const [key, original] of Object.entries(args)) {
      const raw = fields[key] ?? ''
      if (typeof original === 'string') {
        edited[key] = raw
        continue
      }
      try {
        edited[key] = JSON.parse(raw)
      } catch {
        setError(`“${key}” must be valid JSON, like the original value.`)
        return
      }
    }
    setError(null)
    onSave(edited)
  }

  return (
    <form className="stack" onSubmit={handleSubmit}>
      {Object.keys(args).map((key) => {
        const value = fields[key] ?? ''
        const rows = Math.min(12, Math.max(2, value.split('\n').length + Math.floor(value.length / 90)))
        return (
          <label key={key} className="stack" style={{ gap: 4 }}>
            <span className="mono small">{key}</span>
            <textarea
              className="input textarea"
              rows={rows}
              value={value}
              onChange={(event) => setFields((f) => ({ ...f, [key]: event.target.value }))}
            />
          </label>
        )
      })}
      {error && (
        <Callout tone="danger" role="alert">
          {error}
        </Callout>
      )}
      <p className="small muted" style={{ margin: 0 }}>
        Saving checks the new values and replaces this request with a new one. You still approve it separately.
      </p>
      <div className="row">
        <button className="btn" type="button" onClick={onCancel}>
          Discard changes
        </button>
        <button className="btn btn-primary" type="submit" disabled={busy}>
          {busy ? 'Saving…' : 'Save as a new request'}
        </button>
      </div>
    </form>
  )
}
