/**
 * Settings & Governance (SCR-09): the AI model, keys, file access, risk policy and roles. Every profile can look;
 * only an Admin can change anything, and the backend enforces that too. Every change is written to the audit log.
 */
import type { Profile } from '../../../shared/api'
import { FileScopeSection, PolicySection, RolesSection } from '../components/GovernanceSections'
import { KeysSection, ModelSection } from '../components/SettingsSections'
import { Callout } from '../components/ui'
import { api } from '../lib/api'
import { usePolled } from '../lib/usePolled'
import { ConnectedApps } from './Integrations'

interface SettingsProps {
  profile: Profile
  profiles: Profile[]
  /** Reloads profiles and the AI model status shown in the top bar. */
  onAppChanged: () => void
}

export function Settings({ profile, profiles, onAppChanged }: SettingsProps) {
  const settings = usePolled(
    () => api.settings(profile.profile_id),
    `settings:${profile.profile_id}:${profile.role}`,
    () => null
  )
  const data = settings.data

  function changed(): void {
    settings.reload()
    onAppChanged()
  }

  const shared = { profileId: profile.profile_id, onChanged: changed }
  return (
    <>
      <div className="screen-head">
        <div>
          <h1 className="screen-title">Settings &amp; Governance</h1>
          <p className="screen-sub" style={{ margin: 0 }}>
            {data && !data.can_edit
              ? 'Only an Admin can change these. This is what is in force.'
              : 'Changes apply at once and are recorded in the audit log.'}
          </p>
        </div>
      </div>
      {settings.error && (
        <Callout tone="danger" role="alert">
          {settings.error}
        </Callout>
      )}
      <ConnectedApps key={profile.profile_id} profile={profile} />
      {settings.loading && !data && (
        <div className="panel" aria-busy="true">
          <div className="panel-body">
            <div className="skeleton w80" />
            <div className="skeleton w60" />
          </div>
        </div>
      )}
      {data && (
        <div className="settings-grid">
          <ModelSection data={data} {...shared} />
          <KeysSection data={data} {...shared} />
          <FileScopeSection data={data} {...shared} />
          <PolicySection data={data} {...shared} />
          <RolesSection profile={profile} profiles={profiles} canEdit={data.can_edit} onChanged={onAppChanged} />
        </div>
      )}
    </>
  )
}
