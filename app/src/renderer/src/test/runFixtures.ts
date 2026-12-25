/** Fixtures for the W07 run views: queued and limit-stopped runs, replans, memory used, expired approvals. */
import type { Approval, PlanStep, Replan, Run, RunMemoryUse, RunResources } from '../../../shared/api'
import { approval, APPROVAL_ID, plannedRun } from './fixtures'

export const REPLAN_ID = 'e'.repeat(32)
export const FRESH_APPROVAL_ID = '2'.repeat(32)

export const resources: RunResources = {
  limits: { active_time_seconds: 600, tool_calls: 50, total_tokens: 20000 },
  usage: {
    active_time_ms: 65000,
    tool_calls: 12,
    input_tokens: null,
    output_tokens: null,
    total_tokens: null,
    llm_calls: 2,
    token_usage_available: false,
    replans: 0
  },
  limit_reason: null,
  queue_requested_at: null
}

export function step(key: string, overrides: Partial<PlanStep> = {}): PlanStep {
  return {
    key,
    title: `Step ${key}`,
    agent: 'research',
    tool: 'web.search',
    args: {},
    depends_on: [],
    expected_outcome: 'Something useful',
    risk_tier: 'read',
    requires_approval: false,
    status: 'succeeded',
    summary: null,
    verification: null,
    error: null,
    attempts: 1,
    started_at: null,
    finished_at: null,
    ...overrides
  }
}

export const queuedRun: Run = { ...plannedRun, status: 'QUEUED', resources }

export const limitedRun: Run = {
  ...plannedRun,
  status: 'FAILED',
  limit_reason: 'limit_exceeded:tool_calls',
  resources: { ...resources, usage: { ...resources.usage, tool_calls: 50 }, limit_reason: 'limit_exceeded:tool_calls' }
}

export const replan: Replan = {
  attempt_id: REPLAN_ID,
  attempt: 1,
  trigger_step_key: 'S1',
  status: 'completed',
  reason: 'The search source was unreachable, so another source is used.',
  affected_keys: ['S1'],
  replacement_keys: ['S1R1'],
  error: null,
  created_at: '2026-12-07T00:01:00Z',
  finished_at: '2026-12-07T00:02:00Z'
}

export const replannedRun: Run = {
  ...plannedRun,
  status: 'SUCCEEDED',
  steps: [
    step('S1', { title: 'Search the original source', status: 'failed', superseded_by: REPLAN_ID }),
    step('S1R1', { title: 'Search another source', replan_id: REPLAN_ID })
  ],
  replans: [replan],
  resources: { ...resources, usage: { ...resources.usage, replans: 1 } }
}

export const memoryUsed: RunMemoryUse[] = [
  { item_id: 'm1', type: 'preference', content: 'Prefers summaries as bullet points', forgotten: false },
  { item_id: 'm2', type: 'fact', forgotten: true },
  { item_id: 'm3', type: 'contact', forgotten: false }
]

export const expiredApproval: Approval = {
  ...approval,
  status: 'expired',
  decided_at: '2026-12-07T01:00:00Z',
  reason: 'No decision in time.'
}

export const freshApproval: Approval = {
  ...approval,
  approval_id: FRESH_APPROVAL_ID,
  reissued_from: APPROVAL_ID,
  expires_at: '2099-01-01T00:00:00Z'
}
