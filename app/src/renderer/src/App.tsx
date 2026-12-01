/** Boot sequence: backend health -> profiles -> first-run setup or the app shell with the remembered profile. */
import { useCallback, useEffect, useState } from 'react'
import type { LlmStatus, Profile } from '../../shared/api'
import { Shell, useHashRoute } from './components/Shell'
import { Callout } from './components/ui'
import { CommandCenter } from './screens/CommandCenter'
import { ComingSoon } from './screens/ComingSoon'
import { Setup } from './screens/Setup'
import { api, describeError, errorMessage, loadActiveProfileId, saveActiveProfileId } from './lib/api'

type Boot =
  | { stage: 'checking' }
  | { stage: 'unreachable'; reason: string }
  | { stage: 'setup'; version: string }
  | { stage: 'ready'; version: string; profiles: Profile[]; activeId: string }

function pickActive(profiles: Profile[]): string {
  const remembered = loadActiveProfileId()
  return profiles.some((p) => p.profile_id === remembered) && remembered ? remembered : profiles[0].profile_id
}

export default function App() {
  const [boot, setBoot] = useState<Boot>({ stage: 'checking' })
  const [llm, setLlm] = useState<LlmStatus | null>(null)
  const route = useHashRoute()

  const load = useCallback(async (): Promise<void> => {
    try {
      const health = await api.health()
      if (!health.ok || !health.data) {
        setBoot({ stage: 'unreachable', reason: errorMessage(health, 'No response from the backend.') })
        return
      }
      const version = health.data.version
      const profiles = await api.listProfiles()
      if (!profiles.ok || !profiles.data) {
        setBoot({ stage: 'unreachable', reason: errorMessage(profiles, 'Could not load profiles.') })
        return
      }
      if (profiles.data.length === 0) setBoot({ stage: 'setup', version })
      else setBoot({ stage: 'ready', version, profiles: profiles.data, activeId: pickActive(profiles.data) })
      const status = await api.llmStatus()
      if (status.ok && status.data) setLlm(status.data)
    } catch (error: unknown) {
      setBoot({ stage: 'unreachable', reason: describeError(error) })
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  function handleSwitch(profileId: string): void {
    saveActiveProfileId(profileId)
    setBoot((current) => (current.stage === 'ready' ? { ...current, activeId: profileId } : current))
  }

  if (boot.stage === 'checking') {
    return (
      <main className="setup" aria-busy="true">
        <span className="pill st-pending" role="status">
          Checking backend…
        </span>
      </main>
    )
  }
  if (boot.stage === 'unreachable') {
    return (
      <main className="setup">
        <div className="setup-card">
          <Callout tone="danger" role="alert">
            <b>Backend unreachable</b>
            <span className="small">{boot.reason}</span>
          </Callout>
        </div>
      </main>
    )
  }
  if (boot.stage === 'setup') {
    return (
      <Setup
        version={boot.version}
        onCreated={(profile) => {
          saveActiveProfileId(profile.profile_id)
          void load()
        }}
      />
    )
  }

  const profile = boot.profiles.find((p) => p.profile_id === boot.activeId) ?? boot.profiles[0]
  return (
    <Shell
      route={route}
      version={boot.version}
      llm={llm}
      profile={profile}
      profiles={boot.profiles}
      onSwitchProfile={handleSwitch}
    >
      {route === 'command' ? (
        <CommandCenter key={profile.profile_id} profile={profile} llm={llm} />
      ) : (
        <ComingSoon route={route} />
      )}
    </Shell>
  )
}
