/** Fixtures shared by the component tests: profiles, a configured model, a planned run and a pending approval. */
import type { Approval, LlmStatus, Profile, Run } from '../../../shared/api'

export const ADMIN_ID = 'a'.repeat(32)
export const RUN_ID = 'b'.repeat(32)
export const APPROVAL_ID = 'd'.repeat(32)

export const admin: Profile = {
  profile_id: ADMIN_ID,
  display_name: 'Ada Admin',
  role: 'admin',
  created_at: '2026-12-01T00:00:00Z'
}
export const member: Profile = { ...admin, profile_id: 'c'.repeat(32), display_name: 'Milo Member', role: 'member' }
export const auditor: Profile = { ...admin, profile_id: '1'.repeat(32), display_name: 'Quinn Query', role: 'auditor' }

export const llm: LlmStatus = {
  provider: 'gemini',
  label: 'Gemini',
  model: 'gemini-2.0-flash',
  configured: true,
  problem: null,
  key_name: 'GEMINI_API_KEY',
  is_cloud: true,
  privacy_note: null
}

export const plannedRun: Run = {
  run_id: RUN_ID,
  profile_id: ADMIN_ID,
  goal_text: 'Summarise #atlas-dev and the Atlas notes',
  status: 'PLAN_READY',
  summary: null,
  clarifying_question: null,
  clarifications: [],
  steps: [],
  errors: [],
  error_class: null,
  created_at: '2026-12-07T00:00:00Z',
  updated_at: '2026-12-07T00:00:00Z',
  final_report: null,
  started_at: null,
  finished_at: null,
  missing_connectors: []
}

export const approval: Approval = {
  approval_id: APPROVAL_ID,
  run_id: RUN_ID,
  step_key: 'S3',
  tool: 'slack.post_message',
  payload: {
    tool: 'slack.post_message',
    args: { channel: 'atlas-dev', text: 'Agenda: pricing, risks, owners' },
    step: 'S3',
    title: 'Post the agenda in Slack',
    agent: 'communication',
    app: 'Slack',
    risk_tier: 'high_impact'
  },
  payload_hash: 'f'.repeat(64),
  status: 'pending',
  requested_at: '2026-12-07T00:00:00Z',
  expires_at: '2099-01-01T00:00:00Z',
  decided_at: null,
  decided_by: null,
  reason: null,
  edited_from: null,
  goal_text: 'Summarise #atlas-dev and the Atlas notes'
}
