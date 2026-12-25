/**
 * Settings & Governance: file access, the risk policy and roles. Admins edit; everyone else sees what is in force.
 * The backend checks everything again: a tier can only be raised, and the last Admin cannot be demoted.
 */
import { useRef, useState, type FormEvent } from 'react'
import type { FileScopeMode, Profile, RiskTier, Role } from '../../../shared/api'
import { api } from '../lib/api'
import { DeleteProfileConfirm } from './DeleteProfile'
import { Section, type SectionProps } from './SettingsSections'
import { RiskBadge } from './ui'
import { NoticeView, useAction } from './useAction'

const SCOPES: ReadonlyArray<{ mode: FileScopeMode; title: string; detail: string }> = [
  { mode: 'selected_folders', title: 'Selected folders', detail: 'Only the folders listed below.' },
  { mode: 'user_folders', title: 'My user folders', detail: 'Your Windows user folder: Documents, Desktop, Downloads and so on.' },
  { mode: 'whole_pc', title: 'Whole PC', detail: 'Every fixed drive. Deleting still goes to the Recycle Bin, after your approval.' }
]
const ALWAYS_EXCLUDED =
  'Never included, whatever you choose: Windows, Program Files, AppData, other users, .ssh, and hidden or dot-folders.'
const TIERS: readonly RiskTier[] = ['read', 'write', 'high_impact', 'blocked']
const TIER_LABEL: Record<RiskTier, string> = { read: 'Read', write: 'Write', high_impact: 'High-impact', blocked: 'Blocked' }
const ROLE_LABEL: Record<Role, string> = { admin: 'Admin', member: 'Member', auditor: 'Auditor' }

export function FileScopeSection({ data, profileId, onChanged }: SectionProps) {
  const [mode, setMode] = useState<FileScopeMode>(data.file_scope.mode)
  const [folders, setFolders] = useState<string[]>(data.file_scope.folders)
  const [draft, setDraft] = useState('')
  const { busy, notice, run } = useAction(onChanged)
  const canEdit = data.can_edit

  function addFolder(event: FormEvent): void {
    event.preventDefault()
    const path = draft.trim()
    if (path && !folders.includes(path)) setFolders([...folders, path])
    setDraft('')
  }

  function save(): void {
    void run(() => api.saveFileScope(profileId, mode, folders), () => ({
      tone: 'ok',
      text: 'File access saved. The next step that touches files uses it.'
    }))
  }

  return (
    <Section id="settings-files" title="File access" intro={ALWAYS_EXCLUDED}>
      <div className="stack" style={{ gap: 6 }} role="radiogroup" aria-label="Which files AgentOS may use">
        {SCOPES.map((scope) => (
          <label key={scope.mode} className="choice">
            <input
              type="radio"
              name="file-scope"
              value={scope.mode}
              checked={mode === scope.mode}
              disabled={!canEdit}
              onChange={() => setMode(scope.mode)}
            />
            <span className="stack" style={{ gap: 0 }}>
              <b>{scope.title}</b>
              <span className="small muted">{scope.detail}</span>
            </span>
          </label>
        ))}
      </div>
      {mode === 'selected_folders' && (
        <>
          {folders.length === 0 ? (
            <span className="small muted">No folders yet.</span>
          ) : (
            <ul className="folder-list">
              {folders.map((folder) => (
                <li key={folder}>
                  <span className="mono small">{folder}</span>
                  {canEdit && (
                    <button className="btn" type="button" onClick={() => setFolders(folders.filter((f) => f !== folder))}>
                      Remove
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
          {canEdit && (
            <form className="row" onSubmit={addFolder}>
              <input
                className="input mono"
                style={{ flex: 1, minWidth: 200 }}
                aria-label="Full path of a folder to add"
                placeholder="D:\Projects\Atlas"
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
              />
              <button className="btn" type="submit" disabled={!draft.trim()}>
                Add folder
              </button>
            </form>
          )}
        </>
      )}
      {canEdit && (
        <div className="row">
          <button className="btn btn-primary" type="button" disabled={busy} onClick={save}>
            Save file access
          </button>
        </div>
      )}
      <NoticeView notice={notice} />
    </Section>
  )
}

export function PolicySection({ data, profileId, onChanged }: SectionProps) {
  const { policy } = data
  const [tiers, setTiers] = useState<Record<string, RiskTier>>(() =>
    Object.fromEntries(policy.tools.map((tool) => [tool.name, tool.effective]))
  )
  const [minutes, setMinutes] = useState(String(policy.approval_expiry_minutes))
  const { busy, notice, run } = useAction(onChanged)

  function save(event: FormEvent): void {
    event.preventDefault()
    const overrides = Object.fromEntries(
      policy.tools.filter((tool) => tiers[tool.name] !== tool.default).map((tool) => [tool.name, tiers[tool.name]])
    )
    void run(() => api.savePolicy(profileId, overrides, Number(minutes)), () => ({
      tone: 'ok',
      text: 'Policy saved. Every step from now on is decided with it.'
    }))
  }

  return (
    <Section
      id="settings-policy"
      title="Risk policy"
      intro="A tier can be raised above its default, never lowered. High-impact actions always wait for approval of the exact payload; Blocked tools never run."
    >
      <form className="stack" onSubmit={save}>
        <div className="row small">
          <label htmlFor="approval-expiry">Approval requests expire after</label>
          <input
            id="approval-expiry"
            className="input num"
            style={{ width: 80 }}
            type="number"
            min={policy.min_expiry_minutes}
            max={policy.max_expiry_minutes}
            value={minutes}
            disabled={!data.can_edit}
            onChange={(event) => setMinutes(event.target.value)}
          />
          <span>minutes</span>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Tool</th>
                <th>Default</th>
                <th>In force</th>
              </tr>
            </thead>
            <tbody>
              {policy.tools.map((tool) => (
                <tr key={tool.name}>
                  <td>
                    <span className="stack" style={{ gap: 0 }}>
                      <span className="mono">{tool.name}</span>
                      <span className="small muted">{tool.description}</span>
                    </span>
                  </td>
                  <td>
                    <RiskBadge tier={tool.default} />
                  </td>
                  <td>
                    {data.can_edit ? (
                      <select
                        className="input"
                        aria-label={`Tier in force for ${tool.name}`}
                        value={tiers[tool.name]}
                        onChange={(event) => setTiers({ ...tiers, [tool.name]: event.target.value as RiskTier })}
                      >
                        {TIERS.filter((tier) => TIERS.indexOf(tier) >= TIERS.indexOf(tool.default)).map((tier) => (
                          <option key={tier} value={tier}>
                            {TIER_LABEL[tier]}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <RiskBadge tier={tool.effective} />
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {data.can_edit && (
          <div className="row">
            <button className="btn btn-primary" type="submit" disabled={busy}>
              Save policy
            </button>
          </div>
        )}
      </form>
      <NoticeView notice={notice} />
    </Section>
  )
}

interface RolesProps {
  profile: Profile
  profiles: Profile[]
  canEdit: boolean
  onChanged: () => void
}

export function RolesSection({ profile, profiles, canEdit, onChanged }: RolesProps) {
  const { busy, notice, run } = useAction(onChanged)
  const [deleting, setDeleting] = useState<Profile | null>(null)
  const returnFocus = useRef<HTMLElement | null>(null)

  function askDelete(target: Profile, trigger: HTMLElement): void {
    returnFocus.current = trigger
    setDeleting(target)
  }

  function keepProfile(): void {
    setDeleting(null)
    returnFocus.current?.focus()
  }

  function remove(target: Profile, typedName: string): void {
    void run(() => api.deleteProfile(profile.profile_id, target.profile_id, typedName), () => {
      setDeleting(null)
      return { tone: 'ok', text: `${target.display_name} was deleted. Their audit history stays in the log.` }
    })
  }

  function change(target: Profile, role: Role): void {
    void run(() => api.setRole(profile.profile_id, target.profile_id, role), () => ({
      tone: 'ok',
      text: `${target.display_name} is now ${ROLE_LABEL[role]}.`
    }))
  }

  return (
    <Section
      id="settings-roles"
      title="Profiles and roles"
      intro="Admins connect apps and change settings. Members run goals and approve their own actions. Auditors read plans and the audit log but cannot run anything."
    >
      <ul className="settings-list">
        {profiles.map((p) => (
          <li key={p.profile_id} className="row">
            <span className="truncate" style={{ flex: 1, minWidth: 0 }}>
              {p.display_name}
              {p.profile_id === profile.profile_id && <span className="muted"> (you)</span>}
            </span>
            {canEdit ? (
              <select
                className="input"
                aria-label={`Role of ${p.display_name}`}
                value={p.role}
                disabled={busy}
                onChange={(event) => change(p, event.target.value as Role)}
              >
                {(Object.keys(ROLE_LABEL) as Role[]).map((role) => (
                  <option key={role} value={role}>
                    {ROLE_LABEL[role]}
                  </option>
                ))}
              </select>
            ) : (
              <span className="pill st-pending">{ROLE_LABEL[p.role]}</span>
            )}
            {canEdit && (
              <button
                className="btn"
                type="button"
                disabled={busy}
                aria-label={`Delete profile ${p.display_name}`}
                aria-expanded={deleting?.profile_id === p.profile_id}
                onClick={(event) => askDelete(p, event.currentTarget)}
              >
                Delete profile…
              </button>
            )}
          </li>
        ))}
      </ul>
      {canEdit && deleting && (
        <DeleteProfileConfirm
          key={deleting.profile_id}
          target={deleting}
          isSelf={deleting.profile_id === profile.profile_id}
          busy={busy}
          onCancel={keepProfile}
          onConfirm={(typedName) => remove(deleting, typedName)}
        />
      )}
      <NoticeView notice={notice} />
    </Section>
  )
}
