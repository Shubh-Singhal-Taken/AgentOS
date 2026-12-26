/** Status pills for runs, steps and approvals. Every status pairs an icon with a text label (never colour alone). */
import type { ApprovalStatus, RunStatus, StepStatus } from '../../../shared/api'
import { Icon, type IconName } from './ui'

export type Tone = 'pending' | 'running' | 'awaiting' | 'succeeded' | 'partial' | 'failed'

interface Look {
  label: string
  tone: Tone
  icon: IconName
}

const RUN: Record<RunStatus, Look> = {
  CREATED: { label: 'Created', tone: 'pending', icon: 'clock' },
  PLANNING: { label: 'Planning', tone: 'running', icon: 'bolt' },
  CLARIFYING: { label: 'Needs an answer', tone: 'awaiting', icon: 'info' },
  PLAN_READY: { label: 'Plan ready', tone: 'pending', icon: 'eye' },
  QUEUED: { label: 'Queued: waiting for a free slot', tone: 'pending', icon: 'clock' },
  RUNNING: { label: 'Running', tone: 'running', icon: 'bolt' },
  WAITING_FOR_APPROVAL: { label: 'Waiting for approval', tone: 'awaiting', icon: 'approvals' },
  RETRYING: { label: 'Retrying', tone: 'awaiting', icon: 'clock' },
  SUCCEEDED: { label: 'Succeeded', tone: 'succeeded', icon: 'check' },
  PARTIALLY_SUCCEEDED: { label: 'Partly done', tone: 'partial', icon: 'half' },
  FAILED: { label: 'Failed', tone: 'failed', icon: 'x' },
  CANCELLED: { label: 'Cancelled', tone: 'pending', icon: 'x' }
}

const STEP: Record<StepStatus, Look> = {
  pending: { label: 'Waiting', tone: 'pending', icon: 'clock' },
  running: { label: 'Running', tone: 'running', icon: 'bolt' },
  retrying: { label: 'Retrying', tone: 'awaiting', icon: 'clock' },
  awaiting_approval: { label: 'Needs approval', tone: 'awaiting', icon: 'approvals' },
  approved: { label: 'Approved', tone: 'running', icon: 'check' },
  executing: { label: 'Running action', tone: 'running', icon: 'bolt' },
  succeeded: { label: 'Done', tone: 'succeeded', icon: 'check' },
  failed: { label: 'Failed', tone: 'failed', icon: 'x' },
  skipped: { label: 'Skipped', tone: 'pending', icon: 'x' },
  rejected: { label: 'Rejected', tone: 'failed', icon: 'x' },
  expired: { label: 'Expired', tone: 'failed', icon: 'clock' },
  cancelled: { label: 'Cancelled', tone: 'pending', icon: 'x' }
}

const APPROVAL: Record<ApprovalStatus, Look> = {
  pending: { label: 'Pending', tone: 'awaiting', icon: 'clock' },
  approved: { label: 'Approved', tone: 'succeeded', icon: 'check' },
  rejected: { label: 'Rejected', tone: 'failed', icon: 'x' },
  expired: { label: 'Expired', tone: 'failed', icon: 'clock' },
  invalidated: { label: 'Replaced', tone: 'pending', icon: 'pen' }
}

/** The plain-text label of a run status, as its pill shows it (for example "Partly done"). */
export function runStatusLabel(status: RunStatus): string {
  return RUN[status].label
}

export function stepTone(status: StepStatus): Tone {
  return STEP[status].tone
}

export function stepLabel(status: StepStatus): string {
  return STEP[status].label
}

function Pill({ look }: { look: Look }) {
  return (
    <span className={`pill st-${look.tone}`}>
      <Icon name={look.icon} />
      {look.label}
    </span>
  )
}

export function RunStatusPill({ status }: { status: RunStatus }) {
  return <Pill look={RUN[status]} />
}

export function StepStatusPill({ status }: { status: StepStatus }) {
  return <Pill look={STEP[status]} />
}

export function ApprovalStatusPill({ status }: { status: ApprovalStatus }) {
  return <Pill look={APPROVAL[status]} />
}
