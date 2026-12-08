/** App shell: top bar (connection and AI model status), left navigation for the nine screens, profile switcher, and the
 * global command bar. */
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import type { LlmStatus, Profile } from '../../../shared/api'
import { CommandBar } from './CommandBar'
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

export interface NavItem {
  id: RouteId
  label: string
  icon: IconName
}

export const NAV: ReadonlyArray<NavItem> = [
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

const RUN_ID = /^[0-9a-f]{32}$/

export interface Location {
  route: RouteId
  /** A run ID after the route, as in #workspace/<run id>. Anything else is ignored. */
  param: string | null
}

function readLocation(): Location {
  const [id = '', param = ''] = window.location.hash.replace(/^#\/?/, '').split('/')
  const route = NAV.some((item) => item.id === id) ? (id as RouteId) : DEFAULT_ROUTE
  return { route, param: RUN_ID.test(param) ? param : null }
}

export function useHashRoute(): Location {
  const [location, setLocation] = useState<Location>(readLocation)
  useEffect(() => {
    const onChange = (): void => setLocation(readLocation())
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])
  return location
}

export function navigate(route: RouteId, param?: string): void {
  window.location.hash = param ? `${route}/${param}` : route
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
  pendingApprovals: number
  onSwitchProfile: (profileId: string) => void
  children: ReactNode
}

export function Shell({ route, version, llm, profile, profiles, pendingApprovals, onSwitchProfile, children }: ShellProps) {
  const llmLabel = llm ? (llm.configured ? `${llm.label} · ${llm.model}` : 'AI model not set up') : 'Checking AI model…'
  const [commandOpen, setCommandOpen] = useState(false)
  const mainRef = useRef<HTMLElement>(null)
  const commandBarOpenedFrom = useRef<HTMLElement | null>(null)

  /** Remembers the control that has keyboard focus, so that closing the bar can put it back. This has to happen before
   * React renders: the rest of the page becomes inert while the bar is open, which may blur that control. */
  const openCommandBar = useCallback((): void => {
    const active = document.activeElement
    commandBarOpenedFrom.current = active instanceof HTMLElement && active !== document.body ? active : null
    setCommandOpen(true)
  }, [])
  const closeCommandBar = useCallback((): void => setCommandOpen(false), [])

  // Ctrl+K / Cmd+K is the one shortcut that also works inside a text field: opening the command bar is meant to.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.repeat || event.altKey || !(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== 'k') return
      event.preventDefault()
      if (commandOpen) setCommandOpen(false)
      else openCommandBar()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [commandOpen, openCommandBar])

  /** Choosing a destination closes the command bar and navigates. Unlike a plain close, focus does not return to the
   * invoking control: it moves to the destination screen (the bar's cleanup falls back to <main> when the remembered
   * control has been cleared). */
  function go(route: RouteId, param?: string): void {
    const target = `#${param ? `${route}/${param}` : route}`
    commandBarOpenedFrom.current = null
    setCommandOpen(false)
    if (window.location.hash !== target) navigate(route, param)
    window.setTimeout(() => {
      const active = document.activeElement
      if (!active || active === document.body) mainRef.current?.focus()
    }, 0)
  }

  return (
    <div className="app">
      <header className="topbar" inert={commandOpen}>
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            A
          </span>
          AgentOS
        </div>
        <button
          className="command-bar-trigger"
          type="button"
          title="Command bar (Ctrl+K)"
          aria-haspopup="dialog"
          aria-keyshortcuts="Control+k Meta+k"
          onClick={openCommandBar}
        >
          <Icon name="command" />
          Jump to…
          <span className="kbd" aria-hidden="true">
            Ctrl K
          </span>
        </button>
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
      <nav className="rail" aria-label="Main" inert={commandOpen}>
        {NAV.map((item) => (
          <a key={item.id} className="nav-item" href={`#${item.id}`} aria-current={item.id === route ? 'page' : undefined}>
            <Icon name={item.icon} />
            {item.label}
            {item.id === 'approvals' && pendingApprovals > 0 && (
              <span className="nav-badge" aria-label={`${pendingApprovals} waiting`}>
                {pendingApprovals}
              </span>
            )}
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
      <main className="main" id="main" tabIndex={-1} ref={mainRef} inert={commandOpen}>
        <div className="canvas">{children}</div>
      </main>
      <CommandBar
        open={commandOpen}
        onClose={closeCommandBar}
        screens={NAV}
        onNavigate={go}
        profile={profile}
        llm={llm}
        openedFrom={commandBarOpenedFrom}
        fallbackFocus={mainRef}
      />
    </div>
  )
}
