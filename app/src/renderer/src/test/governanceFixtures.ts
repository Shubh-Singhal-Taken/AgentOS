/** Fixtures for the W07 governance tests: recommendations, policy versions, settings and audit events. */
import type { AuditEvent, PolicyVersion, Recommendation, SettingsData } from '../../../shared/api'
import { ADMIN_ID, llm } from './fixtures'

export const WEEKLY_KEY = '0'.repeat(31) + '1'
export const NOTES_KEY = '0'.repeat(31) + '2'

export const weeklyRec: Recommendation = {
  goal_text: 'Summarise #atlas-dev for the week',
  goal_key: WEEKLY_KEY,
  runs: 4,
  last_at: '2026-12-07T00:00:00Z',
  matched_by: 'meaning'
}
export const notesRec: Recommendation = {
  goal_text: 'Tidy the Atlas notes folder',
  goal_key: NOTES_KEY,
  runs: 3,
  last_at: '2026-12-06T00:00:00Z',
  matched_by: 'words'
}

export function settingsData(canEdit: boolean, version = 3): SettingsData {
  return {
    can_edit: canEdit,
    llm: { ...llm, models_folder: '', base_url: '', saved: null, providers: [], saved_fallbacks: [], max_fallbacks: 3, saved_models: [], max_models: 4 },
    keys: [],
    file_scope: { mode: 'selected_folders', folders: [] },
    file_scope_chosen: true,
    has_started_run: true,
    policy: {
      version,
      approval_expiry_minutes: 15,
      min_expiry_minutes: 1,
      max_expiry_minutes: 1440,
      tools: []
    }
  }
}

export const policyVersions: PolicyVersion[] = [
  {
    version: 3,
    policy: { overrides: { 'slack.post_message': 'blocked' }, approval_expiry_minutes: 15 },
    changed_by: ADMIN_ID,
    changed_at: '2026-12-07T02:00:00Z',
    restored_from: 1
  },
  {
    version: 2,
    policy: { overrides: {}, approval_expiry_minutes: 30 },
    changed_by: 'e'.repeat(32),
    changed_at: '2026-12-07T01:00:00Z',
    restored_from: null
  },
  {
    version: 1,
    policy: { overrides: {}, approval_expiry_minutes: 15 },
    changed_by: null,
    changed_at: '2026-12-07T00:00:00Z',
    restored_from: null
  }
]

export const approvalEvent: AuditEvent = {
  seq: 7,
  event_id: '7'.repeat(32),
  ts: '2026-12-07T00:00:00Z',
  actor: `profile:${ADMIN_ID}`,
  profile_id: ADMIN_ID,
  run_id: null,
  event_type: 'approval.approved',
  payload: { status: 'approved' },
  prev_hash: '0'.repeat(64),
  hash: '1'.repeat(64)
}
