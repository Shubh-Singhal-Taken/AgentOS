/** Plain-language names and one-line details for audit events (the backend has already redacted any secrets). */
import type { AgentName, AuditEvent, Profile } from '../../../shared/api'
import { AGENTS } from '../components/ui'

const LABELS: Record<string, string> = {
  'profile.created': 'Profile created',
  'profile.role_changed': 'Role changed',
  'run.created': 'Goal submitted',
  'clarification.requested': 'Question asked',
  'clarification.answered': 'Question answered',
  'plan.validated': 'Plan checked',
  'plan.invalid_draft': 'Plan draft refused',
  'run.started': 'Run started',
  'run.resumed': 'Run resumed after a restart',
  'run.cancelled': 'Run cancelled',
  'run.status': 'Run status changed',
  'run.finished': 'Run finished',
  'step.started': 'Step started',
  'step.retrying': 'Step retried',
  'step.finished': 'Step finished',
  'approval.requested': 'Approval requested',
  'approval.approved': 'Approved',
  'approval.rejected': 'Rejected',
  'approval.expired': 'Approval expired',
  'approval.invalidated': 'Approval withdrawn',
  'action.executing': 'Approved action running',
  'audit.verified': 'Audit chain verified',
  'memory.recalled': 'Memory recalled for planning',
  'memory.created': 'Memory item added',
  'memory.updated': 'Memory item changed',
  'memory.deleted': 'Memory item forgotten',
  'connector.connected': 'App connected',
  'connector.disconnected': 'App disconnected',
  'connector.configured': 'App configured',
  'connector.sign_in_started': 'Sign-in started',
  'settings.llm_changed': 'AI model changed',
  'settings.key_saved': 'Key saved',
  'settings.key_removed': 'Key removed',
  'settings.file_scope_changed': 'File access changed',
  'settings.policy_changed': 'Risk policy changed'
}

const SYSTEM_ACTORS: Record<string, string> = { supervisor: 'Supervisor', system: 'AgentOS', setup: 'First-run setup' }

/** Payload fields worth a glance, in reading order. Everything else is in the expandable payload. */
const DETAIL_KEYS = [
  'step', 'tool', 'status', 'summary', 'verification', 'reason', 'question', 'answer', 'connector', 'key', 'mode',
  'display_name', 'from', 'to', 'role', 'provider', 'model', 'events', 'verified', 'first_bad_seq'
] as const
const MAX_DETAIL = 140

export function eventLabel(type: string): string {
  return LABELS[type] ?? type
}

export function actorName(actor: string, profiles: Profile[]): string {
  if (actor.startsWith('profile:')) {
    const id = actor.slice('profile:'.length)
    return profiles.find((p) => p.profile_id === id)?.display_name ?? 'A removed profile'
  }
  if (actor.startsWith('agent:')) {
    const agent = actor.slice('agent:'.length) as AgentName
    return `${AGENTS[agent]?.name ?? agent} agent`
  }
  return SYSTEM_ACTORS[actor] ?? actor
}

function shown(value: unknown): string {
  const text = typeof value === 'string' ? value : JSON.stringify(value)
  return text.length > MAX_DETAIL ? `${text.slice(0, MAX_DETAIL - 1)}…` : text
}

export function eventDetail(event: AuditEvent): string {
  const payload = event.payload
  return DETAIL_KEYS.filter((key) => payload[key] !== undefined && payload[key] !== null && payload[key] !== '')
    .map((key) => `${key}: ${shown(payload[key])}`)
    .join(' · ')
}

export function stepOf(event: AuditEvent): string | null {
  return typeof event.payload.step === 'string' ? event.payload.step : null
}
