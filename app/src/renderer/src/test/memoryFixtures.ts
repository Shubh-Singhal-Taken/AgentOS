/** Fixtures for the Memory screen panels: a suggestion, an active item with earlier versions, and a small team. */
import type { MemoryItem, MemoryVersion, TeamMember } from '../../../shared/api'
import { RUN_ID } from './fixtures'

export const SUGGESTION_ID = '2'.repeat(32)
export const ITEM_ID = '3'.repeat(32)
export const OLD_VERSION_ID = '4'.repeat(32)
export const NEW_VERSION_ID = '5'.repeat(32)
export const LEAD_ID = '6'.repeat(32)
export const REPORT_ID = '7'.repeat(32)

export const suggestion: MemoryItem = {
  item_id: SUGGESTION_ID,
  type: 'preference',
  content: 'Sam prefers short agendas.',
  source: `run:${RUN_ID}`,
  created_at: '2026-12-20T09:00:00Z',
  updated_at: '2026-12-20T09:00:00Z',
  status: 'suggested'
}

export const activeItem: MemoryItem = {
  item_id: ITEM_ID,
  type: 'project',
  content: 'Atlas launches on 1 March.',
  source: 'manual',
  created_at: '2026-12-01T09:00:00Z',
  updated_at: '2026-12-10T09:00:00Z',
  status: 'active'
}

export const versions: MemoryVersion[] = [
  { version_id: OLD_VERSION_ID, type: 'project', content: 'Atlas launches in January.', change: 'updated', saved_at: '2026-12-02T09:00:00Z' },
  { version_id: NEW_VERSION_ID, type: 'project', content: 'Atlas launches in February.', change: 'restored', saved_at: '2026-12-08T09:00:00Z' }
]

export const lead: TeamMember = {
  member_id: LEAD_ID,
  name: 'Priya Lead',
  role: 'Engineering lead',
  email: 'priya@example.com',
  handle: '@priya',
  timezone: 'Asia/Kolkata',
  reports_to: null,
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z'
}

export const report: TeamMember = {
  ...lead,
  member_id: REPORT_ID,
  name: 'Sam Report',
  role: 'Engineer',
  email: 'sam@example.com',
  handle: '@sam',
  timezone: 'Europe/London',
  reports_to: LEAD_ID
}
