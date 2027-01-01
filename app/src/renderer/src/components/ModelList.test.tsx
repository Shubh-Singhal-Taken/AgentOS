/** AI models in Settings: one ordered list, tried by availability. No model is labelled main or backup. An Admin
 * adds, reorders, removes and saves models; everyone else sees the list with each model's status. */
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import type { ApiRequest, ModelStatus, SettingsData } from '../../../shared/api'
import { admin } from '../test/fixtures'
import { settingsData } from '../test/governanceFixtures'
import { ModelSection } from './SettingsSections'

const apiMock = vi.mocked(window.agentos.api) as unknown as Mock
const PROVIDERS = [
  { id: 'gemini', label: 'Gemini', default_model: 'gemini-3.8-flash', key_name: 'GEMINI_API_KEY' },
  { id: 'groq', label: 'Groq', default_model: 'openai/gpt-oss-20b', key_name: 'GROQ_API_KEY' },
  { id: 'nvidia', label: 'NVIDIA', default_model: 'nvidia/nemotron-3-ultra-550b-a55b', key_name: 'NVIDIA_API_KEY' },
  { id: 'ollama', label: 'Local model (Ollama)', default_model: 'qwen3:4b', key_name: null },
  { id: 'openai_compatible', label: 'OpenAI-compatible endpoint', default_model: '', key_name: 'AGENTOS_LLM_API_KEY' }
]
const GEMINI = { provider: 'gemini', model: 'gemini-3.8-flash', base_url: '' }
const GROQ = { provider: 'groq', model: 'openai/gpt-oss-120b', base_url: '' }

function status(provider: string, model: string, configured: boolean, extra: Partial<ModelStatus> = {}): ModelStatus {
  const label = PROVIDERS.find((p) => p.id === provider)?.label ?? provider
  return { provider, label, model, configured, problem: configured ? null : `${label} is not ready.`, key_name: null,
    is_cloud: true, privacy_note: null, base_url: '', skipped: false, ...extra }
}

function data(canEdit: boolean, llm: Partial<SettingsData['llm']> = {}): SettingsData {
  const base = settingsData(canEdit)
  return { ...base, llm: { ...base.llm, providers: PROVIDERS, saved_models: [GEMINI, GROQ], max_models: 4, ...llm } }
}

function saved(): ApiRequest | undefined {
  return apiMock.mock.calls.map(([r]) => r as ApiRequest).find((r) => r.path === '/api/settings/llm/models')
}

function show(settings: SettingsData): void {
  render(<ModelSection data={settings} profileId={admin.profile_id} onChanged={() => undefined} />)
}

beforeEach(() => {
  apiMock.mockReset()
  apiMock.mockImplementation(async () => ({ ok: true, data: { note: null, settings: data(true) } }))
})

describe('the AI model list', () => {
  it('has no main or backup model, only an order', () => {
    show(data(true))

    expect(screen.queryByText(/backup/i)).toBeNull()
    expect(screen.queryByText(/primary|main model/i)).toBeNull()
    expect(screen.getByRole('group', { name: 'Model 1' })).toBeTruthy()
    expect(screen.getByRole('group', { name: 'Model 2' })).toBeTruthy()
  })

  it('lets an Admin add a model, move it to the top and save the new order', async () => {
    const user = userEvent.setup()
    show(data(true))

    await user.click(screen.getByRole('button', { name: 'Add model' }))
    await user.selectOptions(screen.getByLabelText('Model 3 provider'), 'nvidia')
    await user.click(screen.getByRole('button', { name: 'Move model 3 up' }))
    await user.click(screen.getByRole('button', { name: 'Move model 2 up' }))
    await user.click(screen.getByRole('button', { name: 'Save models' }))

    await waitFor(() => expect(saved()).toBeDefined())
    expect((saved()?.body as { models: unknown[] }).models).toEqual([
      { provider: 'nvidia', model: '', base_url: '' },
      GEMINI,
      GROQ
    ])
    expect(await screen.findByText(/tried in this order/)).toBeTruthy()
  })

  it('sends the endpoint address only for an OpenAI-compatible model', async () => {
    const user = userEvent.setup()
    show(data(true, { saved_models: [GEMINI] }))

    await user.click(screen.getByRole('button', { name: 'Add model' }))
    await user.selectOptions(screen.getByLabelText('Model 2 provider'), 'openai_compatible')
    await user.type(screen.getByLabelText('Model 2 model'), 'deepseek/v4')
    await user.type(screen.getByLabelText('Model 2 endpoint'), 'https://api.example.com/v1')
    await user.click(screen.getByRole('button', { name: 'Save models' }))

    await waitFor(() => expect(saved()).toBeDefined())
    expect((saved()?.body as { models: unknown[] }).models[1]).toEqual({
      provider: 'openai_compatible', model: 'deepseek/v4', base_url: 'https://api.example.com/v1' })
  })

  it('keeps at least one model and stops adding at the limit', async () => {
    const user = userEvent.setup()
    const four = ['a', 'b', 'c', 'd'].map((m) => ({ provider: 'groq', model: m, base_url: '' }))
    show(data(true, { saved_models: four }))

    expect((screen.getByRole('button', { name: 'Add model' }) as HTMLButtonElement).disabled).toBe(true)
    await user.click(screen.getByRole('button', { name: 'Remove model 2' }))
    await user.click(screen.getByRole('button', { name: 'Save models' }))
    await waitFor(() => expect(saved()).toBeDefined())
    expect((saved()?.body as { models: { model: string }[] }).models.map((m) => m.model)).toEqual(['a', 'c', 'd'])

    show(data(true, { saved_models: [GEMINI] }))
    expect((screen.getAllByRole('button', { name: 'Remove model 1' }).at(-1) as HTMLButtonElement).disabled).toBe(true)
  })

  it('shows each model with its own status and which one answers first', () => {
    show(data(true, { configured: true, models: [status('gemini', GEMINI.model, false), status('groq', GROQ.model, true)] }))

    expect(screen.getByText('Gemini is not ready.')).toBeTruthy()
    expect(screen.getByText(/1 of 2 models ready/)).toBeTruthy()
    expect(screen.getByText(/Answering first: Groq · openai\/gpt-oss-120b/)).toBeTruthy()
  })

  it('marks a cloud model after a model on this computer as not used', () => {
    const local = { provider: 'ollama', model: 'qwen3:4b', base_url: '' }
    show(data(true, { saved_models: [local, GROQ],
      models: [status('ollama', 'qwen3:4b', true, { is_cloud: false }), status('groq', GROQ.model, true, { skipped: true })] }))

    expect(screen.getByText('Not used')).toBeTruthy()
    expect(screen.getByLabelText('Ollama models folder (optional)')).toBeTruthy()
  })

  it('shows everyone else the ordered list with no controls', () => {
    show(data(false, { models: [status('gemini', GEMINI.model, true), status('groq', GROQ.model, false)] }))

    expect(screen.getByRole('list', { name: 'AI models, in the order they are tried' }).textContent).toContain(
      'Groq · openai/gpt-oss-120b')
    expect(screen.queryByRole('button', { name: 'Save models' })).toBeNull()
  })
})
