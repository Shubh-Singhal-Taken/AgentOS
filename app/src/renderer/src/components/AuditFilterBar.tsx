/**
 * Audit Logs filters: event type, actor, outcome and free text. The backend does the filtering with bounded,
 * parameterised queries; this bar only decides which values to send. Free text applies after a short pause in typing
 * or at once on Enter.
 */
import { useEffect, useState, type FormEvent } from 'react'
import type { Profile } from '../../../shared/api'

export interface AuditFilterValues {
  eventType: string
  actor: string
  outcome: string
  text: string
}

export const NO_FILTERS: AuditFilterValues = { eventType: '', actor: '', outcome: '', text: '' }

const TEXT_PAUSE_MS = 400
const TEXT_MAX = 100

const EVENT_TYPES: ReadonlyArray<{ value: string; label: string }> = [
  { value: '', label: 'Any' },
  { value: 'run.', label: 'Runs (run.)' },
  { value: 'plan.', label: 'Plans (plan.)' },
  { value: 'step.', label: 'Steps (step.)' },
  { value: 'approval.', label: 'Approvals (approval.)' },
  { value: 'action.', label: 'Actions (action.)' },
  { value: 'memory.', label: 'Memory (memory.)' },
  { value: 'policy.', label: 'Policy (policy.)' },
  { value: 'settings.', label: 'Settings (settings.)' },
  { value: 'profile.', label: 'Profiles (profile.)' },
  { value: 'team.', label: 'Team (team.)' },
  { value: 'resource.', label: 'Resources (resource.)' },
  { value: 'replan.', label: 'Replans (replan.)' }
]

const OUTCOMES: readonly string[] = ['succeeded', 'failed', 'approved', 'rejected', 'expired', 'uncertain']

export function hasFilters(filters: AuditFilterValues): boolean {
  return Boolean(filters.eventType || filters.actor || filters.outcome || filters.text.trim())
}

interface FilterBarProps {
  filters: AuditFilterValues
  profiles: Profile[]
  onChange: (filters: AuditFilterValues) => void
}

export function AuditFilterBar({ filters, profiles, onChange }: FilterBarProps) {
  const [draft, setDraft] = useState(filters.text)

  useEffect(() => {
    if (draft === filters.text) return undefined
    const timer = window.setTimeout(() => onChange({ ...filters, text: draft }), TEXT_PAUSE_MS)
    return () => window.clearTimeout(timer)
  }, [draft, filters, onChange])

  function submitText(event: FormEvent): void {
    event.preventDefault()
    if (draft !== filters.text) onChange({ ...filters, text: draft })
  }

  return (
    <form
      className="row"
      style={{ flexWrap: 'wrap', alignItems: 'flex-end' }}
      role="search"
      aria-label="Filter events"
      onSubmit={submitText}
    >
      <span className="stack" style={{ gap: 2 }}>
        <label className="small" htmlFor="audit-type">
          Event type
        </label>
        <select
          id="audit-type"
          className="input"
          value={filters.eventType}
          onChange={(event) => onChange({ ...filters, eventType: event.target.value })}
        >
          {EVENT_TYPES.map((type) => (
            <option key={type.value || 'any'} value={type.value}>
              {type.label}
            </option>
          ))}
        </select>
      </span>
      <span className="stack" style={{ gap: 2 }}>
        <label className="small" htmlFor="audit-actor">
          By
        </label>
        <select
          id="audit-actor"
          className="input"
          value={filters.actor}
          onChange={(event) => onChange({ ...filters, actor: event.target.value })}
        >
          <option value="">Any</option>
          <option value="supervisor">Supervisor</option>
          <option value="agent:">Agents</option>
          {profiles.map((p) => (
            <option key={p.profile_id} value={`profile:${p.profile_id}`}>
              {p.display_name}
            </option>
          ))}
        </select>
      </span>
      <span className="stack" style={{ gap: 2 }}>
        <label className="small" htmlFor="audit-outcome">
          Outcome
        </label>
        <select
          id="audit-outcome"
          className="input"
          value={filters.outcome}
          onChange={(event) => onChange({ ...filters, outcome: event.target.value })}
        >
          <option value="">Any</option>
          {OUTCOMES.map((outcome) => (
            <option key={outcome} value={outcome}>
              {outcome[0].toUpperCase() + outcome.slice(1)}
            </option>
          ))}
        </select>
      </span>
      <span className="stack" style={{ gap: 2, flex: 1, minWidth: 180 }}>
        <label className="small" htmlFor="audit-text">
          Contains text
        </label>
        <input
          id="audit-text"
          className="input"
          type="search"
          maxLength={TEXT_MAX}
          placeholder="Press Enter to search now"
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
        />
      </span>
      {hasFilters(filters) && (
        <button
          className="btn"
          type="button"
          onClick={() => {
            setDraft('')
            onChange(NO_FILTERS)
          }}
        >
          Clear filters
        </button>
      )}
    </form>
  )
}
