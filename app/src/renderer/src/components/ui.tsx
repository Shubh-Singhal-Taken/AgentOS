/** Small presentational building blocks shared by the screens (icons, risk badges, agent chips, callouts). */
import type { ReactNode } from 'react'
import type { AgentName, RiskTier } from '../../../shared/api'

const PATHS = {
  home: (
    <>
      <path d="M4 11.5L12 5l8 6.5" />
      <path d="M6.5 10v9.5h11V10" />
      <path d="M10.5 19.5v-5h3v5" />
    </>
  ),
  plus: <path d="M12 5v14M5 12h14" />,
  send: (
    <>
      <path d="M12 19V5" />
      <path d="M6 11l6-6 6 6" />
    </>
  ),
  chat: <path d="M5 5h14v10H10l-5 4z" />,
  arrow: <path d="M5 12h14M13 6l6 6-6 6" />,
  dashboard: (
    <>
      <rect x="3" y="3" width="7" height="9" rx="1.5" />
      <rect x="14" y="3" width="7" height="5" rx="1.5" />
      <rect x="14" y="12" width="7" height="9" rx="1.5" />
      <rect x="3" y="16" width="7" height="5" rx="1.5" />
    </>
  ),
  command: (
    <>
      <path d="M4 17l6-5-6-5" />
      <path d="M12 19h8" />
    </>
  ),
  runs: <path d="M3 12h5l2-6 4 12 2-6h5" />,
  graph: (
    <>
      <circle cx="6" cy="6" r="2.5" />
      <circle cx="18" cy="6" r="2.5" />
      <circle cx="12" cy="18" r="2.5" />
      <path d="M7.5 8l3.5 7.5M16.5 8L13 15.5" />
    </>
  ),
  approvals: (
    <>
      <path d="M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6z" />
      <path d="M9 12l2 2 4-4" />
    </>
  ),
  memory: (
    <>
      <ellipse cx="12" cy="6" rx="7" ry="3" />
      <path d="M5 6v6c0 1.7 3.1 3 7 3s7-1.3 7-3V6" />
      <path d="M5 12v6c0 1.7 3.1 3 7 3s7-1.3 7-3v-6" />
    </>
  ),
  integrations: (
    <>
      <path d="M9 7V3M15 7V3" />
      <rect x="6" y="7" width="12" height="6" rx="2" />
      <path d="M12 13v3a5 5 0 0 1-5 5" />
    </>
  ),
  audit: (
    <>
      <path d="M9 6h11M9 12h11M9 18h11" />
      <path d="M4 6h1M4 12h1M4 18h1" />
    </>
  ),
  settings: (
    <>
      <path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1" />
      <circle cx="15" cy="6" r="2" />
      <circle cx="9" cy="12" r="2" />
      <circle cx="17" cy="18" r="2" />
    </>
  ),
  clock: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7v5l3 2" />
    </>
  ),
  check: <path d="M5 12.5l4.5 4.5L19 7" />,
  x: <path d="M6 6l12 12M18 6L6 18" />,
  warn: (
    <>
      <path d="M12 3.5l9.5 17h-19z" />
      <path d="M12 10v4.5M12 17.5v.01" />
    </>
  ),
  lock: (
    <>
      <rect x="5" y="11" width="14" height="10" rx="2" />
      <path d="M8 11V7a4 4 0 0 1 8 0v4" />
    </>
  ),
  info: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 11v5M12 8v.01" />
    </>
  ),
  eye: (
    <>
      <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z" />
      <circle cx="12" cy="12" r="3" />
    </>
  ),
  pen: <path d="M4 20h4L19 9l-4-4L4 16z" />,
  bolt: <path d="M13 2L4 14h7l-1 8 9-12h-7z" />,
  half: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 3a9 9 0 0 1 0 18z" fill="currentColor" />
    </>
  )
} as const

export type IconName = keyof typeof PATHS

export function Icon({ name }: { name: IconName }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {PATHS[name]}
    </svg>
  )
}

const RISK: Record<RiskTier, { className: string; icon: IconName; label: string }> = {
  read: { className: 'risk', icon: 'eye', label: 'Read' },
  write: { className: 'risk risk-write', icon: 'pen', label: 'Write' },
  high_impact: { className: 'risk risk-high', icon: 'bolt', label: 'High-impact' },
  blocked: { className: 'risk risk-blocked', icon: 'lock', label: 'Blocked' }
}

export function RiskBadge({ tier }: { tier: RiskTier }) {
  const { className, icon, label } = RISK[tier]
  return (
    <span className={className}>
      <Icon name={icon} />
      {label}
    </span>
  )
}

export const AGENTS: Record<AgentName, { name: string; initial: string }> = {
  communication: { name: 'Communication', initial: 'C' },
  scheduler: { name: 'Scheduler', initial: 'S' },
  file_data: { name: 'File & Data', initial: 'F' },
  research: { name: 'Research', initial: 'R' },
  memory: { name: 'Memory', initial: 'M' }
}

export function AgentChip({ agent }: { agent: AgentName }) {
  const { name, initial } = AGENTS[agent]
  return (
    <span className="agent">
      <i aria-hidden="true">{initial}</i>
      {name}
    </span>
  )
}

type Tone = 'info' | 'warn' | 'danger' | 'ok'
const TONE_ICON: Record<Tone, IconName> = { info: 'info', warn: 'warn', danger: 'warn', ok: 'check' }

export function Callout({ tone, children, role }: { tone: Tone; children: ReactNode; role?: 'alert' | 'status' }) {
  return (
    <div className={`callout callout-${tone}`} role={role}>
      <Icon name={TONE_ICON[tone]} />
      <div className="stack">{children}</div>
    </div>
  )
}

export function joinKeys(keys: string[]): string {
  if (keys.length <= 1) return keys.join('')
  return `${keys.slice(0, -1).join(', ')} and ${keys[keys.length - 1]}`
}
