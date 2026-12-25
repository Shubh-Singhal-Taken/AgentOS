/**
 * Settings & Governance: the confirmation for deleting a profile. The Admin types the profile's exact display name;
 * the delete button stays disabled until it matches. The backend checks the name again and refuses to delete the last
 * Admin or a profile with a run in progress.
 */
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import type { Profile } from '../../../shared/api'
import { Icon } from './ui'

interface DeleteProfileProps {
  target: Profile
  isSelf: boolean
  busy: boolean
  onCancel: () => void
  onConfirm: (typedName: string) => void
}

export function DeleteProfileConfirm({ target, isSelf, busy, onCancel, onConfirm }: DeleteProfileProps) {
  const [typed, setTyped] = useState('')
  const inputRef = useRef<HTMLInputElement>(null)
  const matches = typed.trim() === target.display_name
  const headingId = `delete-profile-${target.profile_id}`
  const inputId = `${headingId}-name`

  useEffect(() => {
    inputRef.current?.focus()
  }, [])

  function submit(event: FormEvent): void {
    event.preventDefault()
    if (matches && !busy) onConfirm(typed.trim())
  }

  function cancelOnEscape(event: KeyboardEvent): void {
    if (event.key === 'Escape') {
      event.preventDefault()
      onCancel()
    }
  }

  return (
    <form
      className="callout callout-danger"
      role="group"
      aria-labelledby={headingId}
      onSubmit={submit}
      onKeyDown={cancelOnEscape}
    >
      <Icon name="warn" />
      <div className="stack">
        <b id={headingId}>Delete {target.display_name}?</b>
        <span className="small">
          This permanently deletes the profile with its runs, memory, team directory and recommendations. The audit
          history stays, so past decisions and actions remain traceable.
          {isSelf && ' This is your own profile: AgentOS switches to another profile afterwards.'}
        </span>
        <label className="small" htmlFor={inputId}>
          Type <b>{target.display_name}</b> to confirm
        </label>
        <input
          ref={inputRef}
          id={inputId}
          className="input"
          autoComplete="off"
          spellCheck={false}
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
        />
        <div className="row">
          <button className="btn" type="button" onClick={onCancel}>
            Keep profile
          </button>
          <button className="btn btn-danger" type="submit" disabled={!matches || busy}>
            {busy ? 'Deleting…' : 'Delete profile'}
          </button>
        </div>
      </div>
    </form>
  )
}
