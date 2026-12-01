/** App shell: top bar (connection and AI model status), left navigation for the nine screens, profile switcher. */
import { useEffect, useState, type ReactNode } from 'react'
import type { LlmStatus, Profile } from '../../../shared/api'
import { Icon, type IconName } from './ui'

export type RouteId =
  | 'dashboard'
  | 'command'
  | 'workspace'
  | 'orchestration'
  | 'approvals'
  | 'memory'
  | 'integrations'
  | 'audit'
  | 'settings'

export const NAV: ReadonlyArray<{ id: RouteId; label: string; icon: IconName }> = [
  { id: 'dashboard', label: 'Dashboard', icon: 'dashboard' },
  { id: 'command', label: 'Command Center', icon: 'command' },
  { id: 'workspace', label: 'Execution Workspace', icon: 'runs' },
  { id: 'orchestration', label: 'Orchestration', icon: 'graph' },
  { id: 'approvals', label: 'Approvals', icon: 'approvals' },
  { id: 'memory', label: 'Memory', icon: 'memory' },
  { id: 'integrations', label: 'Integrations', icon: 'integrations' },
  { id: 'audit', label: 'Audit Logs', icon: 'audit' },
  { id: 'settings', label: 'Settings & Governance', icon: 'settings' }
]

const DEFAULT_ROUTE: RouteId = 'command'
const ROLE_LABEL: Record<Profile['role'], string> = { admin: 'Admin', member: 'Member', auditor: 'Auditor' }

function readRoute(): RouteId {
  const id = window.location.hash.replace(/^#\/?/, '')
  return NAV.some((item) => item.id === id) ? (id as RouteId) : DEFAULT_ROUTE
}

export function useHashRoute(): RouteId {
  const [route, setRoute] = useState<RouteId>(readRoute)
  useEffect(() => {
    const onChange = (): void => setRoute(readRoute())
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])
  return route
}

function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? '')
    .join('')
}

interface ShellProps {
  route: RouteId
  version: string
  llm: LlmStatus | null
  profile: Profile
  profiles: Profile[]
  onSwitchProfile: (profileId: string) => void
  children: ReactNode
}

export function Shell({ route, version, llm, profile, profiles, onSwitchProfile, children }: ShellProps) {
  const llmLabel = llm ? (llm.configured ? `${llm.label} · ${llm.model}` : 'AI model not set up') : 'Checking AI model…'
  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            A
          </span>
          AgentOS
        </div>
        <div className="topbar-right">
          <span className={`pill ${llm && !llm.configured ? 'st-awaiting' : 'st-pending'}`} title="AI model used for planning">
            <Icon name={llm && !llm.configured ? 'warn' : 'bolt'} />
            {llmLabel}
          </span>
          <span className="pill st-succeeded" role="status">
            <Icon name="check" />
            Backend connected · v{version}
          </span>
        </div>
      </header>
      <nav className="rail" aria-label="Main">
        {NAV.map((item) => (
          <a key={item.id} className="nav-item" href={`#${item.id}`} aria-current={item.id === route ? 'page' : undefined}>
            <Icon name={item.icon} />
            {item.label}
          </a>
        ))}
        <div className="rail-foot">
          <div className="profile">
            <span className="avatar" aria-hidden="true">
              {initials(profile.display_name)}
            </span>
            <div className="stack" style={{ gap: 0, minWidth: 0 }}>
              <b className="truncate">{profile.display_name}</b>
              <span className="small muted">{ROLE_LABEL[profile.role]}</span>
            </div>
          </div>
          {profiles.length > 1 && (
            <label className="small muted switcher">
              Switch profile
              <select value={profile.profile_id} onChange={(event) => onSwitchProfile(event.target.value)}>
                {profiles.map((p) => (
                  <option key={p.profile_id} value={p.profile_id}>
                    {p.display_name} ({ROLE_LABEL[p.role]})
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
      </nav>
      <main className="main" id="main">
        <div className="canvas">{children}</div>
      </main>
    </div>
  )
}
