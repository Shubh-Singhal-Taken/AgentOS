/** Backup AI models in Settings: an Admin adds, reorders, removes and saves backups; everyone else sees them with each
 * model's status; saved cloud backups are reported as unused while a local model is chosen. */
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import type { ApiRequest, SettingsData } from '../../../shared/api'
import { admin } from '../test/fixtures'
import { settingsData } from '../test/governanceFixtures'
import { ModelBackups } from './ModelBackups'
import { ModelSection } from './SettingsSections'

const apiMock = vi.mocked(window.agentos.api) as unknown as Mock
const PROVIDERS = [
  { id: 'gemini', label: 'Gemini', default_model: 'gemini-3.8-flash', key_name: 'GEMINI_API_KEY' },
  { id: 'groq', label: 'Groq', default_model: 'openai/gpt-oss-20b', key_name: 'GROQ_API_KEY' },
  { id: 'openai_compatible', label: 'OpenAI-compatible endpoint', default_model: '', key_name: 'AGENTOS_LLM_API_KEY' }
]

function data(canEdit: boolean, llm: Partial<SettingsData['llm']> = {}): SettingsData {
  const base = settingsData(canEdit)
  return { ...base, llm: { ...base.llm, providers: PROVIDERS, ...llm } }
}

function saved(): ApiRequest | undefined {
  return apiMock.mock.calls.map(([r]) => r as ApiRequest).find((r) => r.path === '/api/settings/llm/fallbacks')
}

beforeEach(() => {
  apiMock.mockReset()
  apiMock.mockImplementation(async () => ({ ok: true, data: { note: null, settings: data(true) } }))
})

describe('backup models', () => {
  it('lets an Admin add, reorder and save backups in the order they are tried', async () => {
    const user = userEvent.setup()
    render(
      <ModelBackups
        data={data(true, { saved_fallbacks: [{ provider: 'groq', model: 'openai/gpt-oss-120b', base_url: '' }] })}
        profileId={admin.profile_id}
        onChanged={() => undefined}
      />
    )

    await user.click(screen.getByRole('button', { name: 'Add backup' }))
    await user.selectOptions(screen.getByLabelText('Backup 2 provider'), 'openai_compatible')
    await user.type(screen.getByLabelText('Backup 2 model'), 'openai/gpt-oss-120b:free')
    await user.type(screen.getByLabelText('Backup 2 endpoint'), 'https://vaaya.ai/api/llm/v1')
    await user.click(screen.getByRole('button', { name: 'Move backup 2 up' }))
    await user.click(screen.getByRole('button', { name: 'Save backups' }))

    await waitFor(() => expect(saved()).toBeDefined())
    expect(saved()?.body).toEqual({
      models: [
        { provider: 'openai_compatible', model: 'openai/gpt-oss-120b:free', base_url: 'https://vaaya.ai/api/llm/v1' },
        { provider: 'groq', model: 'openai/gpt-oss-120b', base_url: '' }
      ]
    })
    expect(await screen.findByText(/these are tried in order/)).toBeTruthy()
  })

  it('removes a backup and stops adding at the limit', async () => {
    const user = userEvent.setup()
    const three = ['a', 'b', 'c'].map((m) => ({ provider: 'groq', model: m, base_url: '' }))
    render(<ModelBackups data={data(true, { saved_fallbacks: three })} profileId={admin.profile_id} onChanged={() => undefined} />)

    expect((screen.getByRole('button', { name: 'Add backup' }) as HTMLButtonElement).disabled).toBe(true)
    await user.click(screen.getByRole('button', { name: 'Remove backup 2' }))
    await user.click(screen.getByRole('button', { name: 'Save backups' }))

    await waitFor(() => expect(saved()).toBeDefined())
    expect((saved()?.body as { models: { model: string }[] }).models.map((m) => m.model)).toEqual(['a', 'c'])
  })

  it('shows everyone else the list with each backup status and no controls', () => {
    render(
      <ModelBackups
        data={data(false, {
          saved_fallbacks: [{ provider: 'groq', model: '', base_url: '' }],
          fallbacks: [
            {
              provider: 'groq',
              label: 'Groq',
              model: 'openai/gpt-oss-20b',
              configured: false,
              problem: 'Groq is selected but GROQ_API_KEY is not set.',
              key_name: 'GROQ_API_KEY',
              is_cloud: true,
              privacy_note: null,
              base_url: ''
            }
          ]
        })}
        profileId={admin.profile_id}
        onChanged={() => undefined}
      />
    )

    expect(screen.getByRole('list', { name: 'Backup models' }).textContent).toContain('Groq · openai/gpt-oss-20b')
    expect(screen.getByText('Not ready')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Save backups' })).toBeNull()
  })

  it('says when saved cloud backups are not used because a local model is chosen', () => {
    render(<ModelBackups data={data(true, { fallbacks_skipped: 2 })} profileId={admin.profile_id} onChanged={() => undefined} />)

    expect(screen.getByText(/2 saved cloud backups are not used/)).toBeTruthy()
  })

  it('marks the model as ready through a backup when only a backup can answer', () => {
    render(<ModelSection data={data(true, { configured: true, primary_ready: false })} profileId={admin.profile_id} onChanged={() => undefined} />)

    expect(screen.getByText('Ready (backup)')).toBeTruthy()
  })
})
