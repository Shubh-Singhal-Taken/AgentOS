/** Shared test setup: a stub window.agentos bridge (tests override its answers per case) and RTL cleanup. */
import { afterEach, vi } from 'vitest'
import { cleanup } from '@testing-library/react'
import type { AgentOsBridge } from '../../../shared/api'

const bridge: AgentOsBridge = {
  health: vi.fn(async () => ({ ok: true, data: { status: 'ok', version: 'test' } })),
  api: vi.fn(async () => ({ ok: false, error: { class: 'unavailable', message: 'No answer was stubbed for this request.' } })),
  decide: vi.fn(async () => ({ ok: false, error: { class: 'unavailable', message: 'No decision was stubbed.' } })),
  notify: vi.fn(async () => undefined),
  onOpenApproval: vi.fn(() => () => undefined),
  openRun: vi.fn(async () => undefined),
  onOpenRun: vi.fn(() => () => undefined),
  overlayContext: vi.fn(async () => ({ id: 0, chips: [] }))
}
window.agentos = bridge

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})
