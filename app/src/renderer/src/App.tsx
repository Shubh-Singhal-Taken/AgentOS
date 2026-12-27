/** Boot sequence: backend health -> profiles -> first-run setup or the app shell with the remembered profile. */
import { useCallback, useEffect, useRef, useState } from 'react'
import type { LlmStatus, Profile } from '../../shared/api'
import { Shell, navigate, useHashRoute } from './components/Shell'
import { Callout } from './components/ui'
import { useBriefWatch } from './components/home/useBriefWatch'
import { ApprovalCenter, type ApprovalFocus } from './screens/ApprovalCenter'
import { AuditLogs } from './screens/AuditLogs'
import { CommandCenter } from './screens/CommandCenter'
import { Dashboard } from './screens/Dashboard'
import { ComingSoon } from './screens/ComingSoon'
import { Home } from './screens/Home'
import { Integrations } from './screens/Integrations'
import { Memory } from './screens/Memory'
import { Orchestration } from './screens/Orchestration'
import { Overlay } from './screens/Overlay'
import { Settings } from './screens/Settings'
import { Setup } from './screens/Setup'
import { Workspace } from './screens/Workspace'
import { api, describeError, errorMessage, loadActiveProfileId, saveActiveProfileId } from './lib/api'
import { usePolled } from './lib/usePolled'

const APPROVAL_WATCH_MS = 4000

type Boot =
  | { stage: 'checking' }
  | { stage: 'unreachable'; reason: string }
  | { stage: 'setup'; version: string }
  | { stage: 'ready'; version: string; profiles: Profile[]; activeId: string }

function pickActive(profiles: Profile[]): string {
  const remembered = loadActiveProfileId()
  return profiles.some((p) => p.profile_id === remembered) && remembered ? remembered : profiles[0].profile_id
}

/** The overlay window loads the same page with #overlay; it never navigates, so this is read once. */
export function isOverlayView(): boolean {
  return window.location.hash === '#overlay'
}

export default function App() {
  const [boot, setBoot] = useState<Boot>({ stage: 'checking' })
  const [isOverlay] = useState(isOverlayView)
  const [llm, setLlm] = useState<LlmStatus | null>(null)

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
  if (boot.stage === 'setup' && isOverlay) {
    return (
      <main className="overlay">
        <div className="overlay-body">
          <Callout tone="info">Open AgentOS and create your profile first. Then this shortcut is ready.</Callout>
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
  if (isOverlay) return <Overlay key={profile.profile_id} profile={profile} />
  return (
    <ReadyApp
      key={profile.profile_id}
      version={boot.version}
      llm={llm}
      profile={profile}
      profiles={boot.profiles}
      onSwitchProfile={handleSwitch}
      onReload={() => void load()}
    />
  )
}

/** Watches the profile's pending approvals: the count drives the navigation badge, and each new request raises a
 * Windows notification (shown by the main process only while the window is not in focus). */
function useApprovalWatch(profile: Profile): { count: number; refresh: () => void } {
  const seen = useRef<Set<string>>(new Set())
  const pending = usePolled(
    () => api.listApprovals(profile.profile_id, 'pending'),
    `watch:${profile.profile_id}`,
    () => APPROVAL_WATCH_MS
  )
  useEffect(() => {
    for (const approval of pending.data ?? []) {
      if (seen.current.has(approval.approval_id)) continue
      seen.current.add(approval.approval_id)
      // The approval ID makes the notification a direct link: clicking it opens this request in the Approval Center.
      void api.notify(
        'Approval needed · AgentOS',
        `${approval.payload.title}. From: ${approval.goal_text}`,
        approval.approval_id
      )
    }
  }, [pending.data])
  return { count: pending.data?.length ?? 0, refresh: pending.reload }
}

interface ReadyAppProps {
  version: string
  llm: LlmStatus | null
  profile: Profile
  profiles: Profile[]
  onSwitchProfile: (profileId: string) => void
  /** Reloads profiles and the AI model status (after a change in Settings). */
  onReload: () => void
}

/** The app once a profile is active: the shell around the screen the route names. Exported for component tests. */
export function ReadyApp({ version, llm, profile, profiles, onSwitchProfile, onReload }: ReadyAppProps) {
  const { route, param } = useHashRoute()
  const approvals = useApprovalWatch(profile)
  // A morning brief prepared on schedule while the app is open raises a notification, like a new approval request.
  useBriefWatch(profile)
  const [approvalClicks, setApprovalClicks] = useState(0)

  // Clicking an approval notification in Windows opens that request through the same route as any other link to it.
  useEffect(
    () =>
      api.onOpenApproval((approvalId) => {
        navigate('approvals', approvalId)
        setApprovalClicks((current) => current + 1)
      }),
    []
  )
  // A run started from the hotkey overlay opens here.
  useEffect(() => api.onOpenRun((runId) => navigate('workspace', runId)), [])
  // A click on the same notification again must bring the request back into view, so the token changes every time.
  const approvalFocus: ApprovalFocus | null = route === 'approvals' && param ? { id: param, token: approvalClicks } : null

  function screen() {
    switch (route) {
      case 'home':
        return <Home profile={profile} llm={llm} threadId={param} />
      case 'command':
        return <CommandCenter profile={profile} llm={llm} />
      case 'workspace':
        return <Workspace profile={profile} runId={param} />
      case 'orchestration':
        return <Orchestration profile={profile} runId={param} />
      case 'approvals':
        return <ApprovalCenter profile={profile} onChanged={approvals.refresh} focus={approvalFocus} />
      case 'integrations':
        return <Integrations profile={profile} />
      case 'settings':
        return <Settings profile={profile} profiles={profiles} onAppChanged={onReload} />
      case 'audit':
        return <AuditLogs profile={profile} profiles={profiles} runId={param} />
      case 'memory':
        return <Memory profile={profile} />
      case 'dashboard':
        return <Dashboard profile={profile} />
      default:
        return <ComingSoon route={route} />
    }
  }

  return (
    <Shell
      route={route}
      version={version}
      llm={llm}
      profile={profile}
      profiles={profiles}
      pendingApprovals={approvals.count}
      onSwitchProfile={onSwitchProfile}
    >
      {screen()}
    </Shell>
  )
}
