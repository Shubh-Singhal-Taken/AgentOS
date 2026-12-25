/**
 * Settings & Governance: every saved risk policy, newest first. Everyone can look; an Admin can make an earlier
 * version current again. A restore is saved as a new version, so the history itself is never rewritten.
 */
import type { PolicyVersion, Profile, SettingsData } from '../../../shared/api'
import { api } from '../lib/api'
import { formatTime } from '../lib/format'
import { usePolled } from '../lib/usePolled'
import { Section } from './SettingsSections'
import { Callout } from './ui'
import { NoticeView, useAction } from './useAction'

interface PolicyHistoryProps {
  data: SettingsData
  profileId: string
  profiles: Profile[]
  /** Called with the new version number after a restore, so the settings and the policy form show it. */
  onRestored: (version: number) => void
}

export function changedByName(changedBy: string | null, profiles: Profile[]): string {
  if (!changedBy) return 'AgentOS'
  const id = changedBy.startsWith('profile:') ? changedBy.slice('profile:'.length) : changedBy
  return profiles.find((p) => p.profile_id === id)?.display_name ?? 'A removed profile'
}

function policySummary(version: PolicyVersion): string {
  const raised = Object.keys(version.policy.overrides ?? {}).length
  const tools = raised === 0 ? 'every tool at its default tier' : `${raised} ${raised === 1 ? 'tool' : 'tools'} raised`
  return `${tools}; approvals expire after ${version.policy.approval_expiry_minutes} minutes`
}

export function PolicyHistory({ data, profileId, profiles, onRestored }: PolicyHistoryProps) {
  const current = data.policy.version ?? null
  const history = usePolled(
    () => api.policyHistory(profileId),
    `policy-history:${profileId}:${current ?? 'none'}`,
    () => null
  )
  const { busy, notice, run } = useAction(history.reload)
  const versions = history.data ?? []

  function restore(version: number): void {
    void run(() => api.restorePolicy(profileId, version), (change) => {
      const now = change.settings.policy.version ?? null
      onRestored(now ?? version)
      return {
        tone: 'ok',
        text: now ? `Version ${version} restored as version ${now}. It is in force now.` : `Version ${version} restored.`
      }
    })
  }

  return (
    <Section
      id="settings-policy-history"
      title="Policy history"
      intro={
        current
          ? `Version ${current} is in force. Restoring an earlier version saves it again as a new version.`
          : 'No policy has been saved yet.'
      }
    >
      {history.error && (
        <Callout tone="danger" role="alert">
          {history.error}
        </Callout>
      )}
      {!history.loading && !history.error && versions.length === 0 && (
        <p className="small muted" style={{ margin: 0 }}>
          No saved versions yet.
        </p>
      )}
      {versions.length > 0 && (
        <ul className="settings-list" aria-label="Saved policy versions, newest first">
          {versions.map((version) => {
            const isCurrent = version.version === current
            return (
              <li key={version.version} className="row">
                <span className="stack" style={{ gap: 0, flex: 1, minWidth: 0 }}>
                  <span>
                    <b>Version {version.version}</b>
                    {isCurrent && <span className="pill st-succeeded" style={{ marginLeft: 8 }}>In force</span>}
                  </span>
                  <span className="small muted">
                    {formatTime(version.changed_at)} by {changedByName(version.changed_by, profiles)}
                    {version.restored_from !== null && ` · restored from v${version.restored_from}`}
                  </span>
                  <span className="small muted">{policySummary(version)}</span>
                </span>
                {data.can_edit && !isCurrent && (
                  <button
                    className="btn"
                    type="button"
                    disabled={busy}
                    aria-label={`Restore version ${version.version}`}
                    onClick={() => restore(version.version)}
                  >
                    Restore
                  </button>
                )}
              </li>
            )
          })}
        </ul>
      )}
      <NoticeView notice={notice} />
    </Section>
  )
}
