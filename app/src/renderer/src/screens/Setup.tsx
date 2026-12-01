/** First-run setup: create the first profile, which is always an Admin (it manages integrations and policy). */
import { useState, type FormEvent } from 'react'
import type { Profile } from '../../../shared/api'
import { Callout } from '../components/ui'
import { api, describeError, errorMessage } from '../lib/api'

interface SetupProps {
  version: string
  onCreated: (profile: Profile) => void
}

export function Setup({ version, onCreated }: SetupProps) {
  const [name, setName] = useState('')
  const [isSaving, setIsSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function handleSubmit(event: FormEvent): Promise<void> {
    event.preventDefault()
    setIsSaving(true)
    setError(null)
    try {
      const result = await api.createProfile(name.trim(), 'admin')
      if (result.ok && result.data) onCreated(result.data)
      else setError(errorMessage(result, 'The profile could not be created.'))
    } catch (err: unknown) {
      setError(describeError(err))
    } finally {
      setIsSaving(false)
    }
  }

  return (
    <main className="setup">
      <div className="setup-card panel">
        <div className="panel-body">
          <div className="brand">
            <span className="brand-mark" aria-hidden="true">
              A
            </span>
            AgentOS
          </div>
          <span className="pill st-succeeded setup-status" role="status">
            Backend connected · v{version}
          </span>
          <h1 className="screen-title">Create your profile</h1>
          <p className="muted" style={{ margin: 0 }}>
            The first profile is the <b>Admin</b>: it connects apps, sets which actions need approval, and can add
            Member and Auditor profiles later. Everything stays on this computer.
          </p>
          <form className="stack" onSubmit={handleSubmit}>
            <label className="label" htmlFor="display-name">
              Your name
            </label>
            <input
              id="display-name"
              className="input"
              value={name}
              maxLength={60}
              autoFocus
              onChange={(event) => setName(event.target.value)}
              placeholder="e.g. Arjun Mehta"
            />
            {error && (
              <Callout tone="danger" role="alert">
                {error}
              </Callout>
            )}
            <div className="row" style={{ justifyContent: 'flex-end' }}>
              <button className="btn btn-primary" type="submit" disabled={isSaving || !name.trim()}>
                {isSaving ? 'Creating…' : 'Create Admin profile'}
              </button>
            </div>
          </form>
        </div>
      </div>
    </main>
  )
}
