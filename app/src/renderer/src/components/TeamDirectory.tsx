/** The team directory: who is who, how to reach them and who reports to whom. Planning uses it to address messages
 * and schedule across time zones. Auditors can read it but not change it. */
import { useState, type FormEvent, type ReactNode } from 'react'
import type { TeamMember, TeamMemberInput } from '../../../shared/api'
import { api } from '../lib/api'
import { usePolled } from '../lib/usePolled'
import { Callout } from './ui'
import { NoticeView, useAction, type Notice } from './useAction'

const MAX_NAME = 100
const MAX_ROLE = 100
const MAX_EMAIL = 254
const MAX_HANDLE = 81
const MAX_ZONE = 64
const INDENT_PX = 20

interface Row {
  member: TeamMember
  depth: number
}

/** Members in reporting order: each manager followed by their reports, indented one level deeper. */
export function hierarchy(members: TeamMember[]): Row[] {
  const ids = new Set(members.map((m) => m.member_id))
  const byName = [...members].sort((a, b) => a.name.localeCompare(b.name))
  const rows: Row[] = []
  const seen = new Set<string>()
  function visit(member: TeamMember, depth: number): void {
    if (seen.has(member.member_id)) return
    seen.add(member.member_id)
    rows.push({ member, depth })
    byName.filter((m) => m.reports_to === member.member_id).forEach((m) => visit(m, depth + 1))
  }
  byName.filter((m) => !m.reports_to || !ids.has(m.reports_to)).forEach((m) => visit(m, 0))
  byName.forEach((m) => visit(m, 0)) // anyone left over (a reporting loop) still shows up
  return rows
}

const blankToNull = (value: string): string | null => (value.trim() ? value.trim() : null)

interface FormProps {
  profileId: string
  members: TeamMember[]
  editing: TeamMember | null
  onDone: (notice: Notice | null) => void
  onChanged: () => void
}

function MemberForm({ profileId, members, editing, onDone, onChanged }: FormProps) {
  const [name, setName] = useState(editing?.name ?? '')
  const [role, setRole] = useState(editing?.role ?? '')
  const [email, setEmail] = useState(editing?.email ?? '')
  const [handle, setHandle] = useState(editing?.handle ?? '')
  const [timezone, setTimezone] = useState(editing?.timezone ?? '')
  const [reportsTo, setReportsTo] = useState(editing?.reports_to ?? '')
  const { busy, notice, run } = useAction(onChanged)
  const prefix = editing ? `team-edit-${editing.member_id}` : 'team-new'
  const managers = members.filter((m) => m.member_id !== editing?.member_id)

  function submit(event: FormEvent): void {
    event.preventDefault()
    const input: TeamMemberInput = {
      name: name.trim(),
      role: role.trim(),
      email: blankToNull(email),
      handle: blankToNull(handle),
      timezone: blankToNull(timezone),
      reports_to: reportsTo || null
    }
    void run(
      () => (editing ? api.editTeamMember(profileId, editing.member_id, input) : api.addTeamMember(profileId, input)),
      (saved) => {
        if (editing) {
          onDone({ tone: 'ok', text: `Saved the changes to ${saved.name}.` })
          return null
        }
        setName('')
        setRole('')
        setEmail('')
        setHandle('')
        setTimezone('')
        setReportsTo('')
        return { tone: 'ok', text: `Added ${saved.name} to the team directory.` }
      }
    )
  }

  const field = (id: string, label: string, input: ReactNode) => (
    <div className="stack" style={{ gap: 4 }}>
      <label className="small" htmlFor={`${prefix}-${id}`}>
        {label}
      </label>
      {input}
    </div>
  )

  return (
    <form className="stack" onSubmit={submit} aria-labelledby={`${prefix}-title`}>
      <span id={`${prefix}-title`} className="label">
        {editing ? `Edit ${editing.name}` : 'Add a team member'}
      </span>
      <div className="settings-grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 8 }}>
        {field('name', 'Name (required)', (
          <input id={`${prefix}-name`} className="input" required maxLength={MAX_NAME} value={name}
            autoFocus={editing !== null}
            onChange={(e) => setName(e.target.value)} />
        ))}
        {field('role', 'Role', (
          <input id={`${prefix}-role`} className="input" maxLength={MAX_ROLE} placeholder="Product manager" value={role}
            onChange={(e) => setRole(e.target.value)} />
        ))}
        {field('email', 'Email', (
          <input id={`${prefix}-email`} className="input" type="email" maxLength={MAX_EMAIL} placeholder="sam@example.com"
            value={email} onChange={(e) => setEmail(e.target.value)} />
        ))}
        {field('handle', 'Chat handle', (
          <input id={`${prefix}-handle`} className="input mono" maxLength={MAX_HANDLE} placeholder="@sam" value={handle}
            onChange={(e) => setHandle(e.target.value)} />
        ))}
        {field('timezone', 'Time zone', (
          <input id={`${prefix}-timezone`} className="input mono" maxLength={MAX_ZONE} placeholder="Europe/London"
            value={timezone} onChange={(e) => setTimezone(e.target.value)} />
        ))}
        {field('reports', 'Reports to', (
          <select id={`${prefix}-reports`} className="input" value={reportsTo} onChange={(e) => setReportsTo(e.target.value)}>
            <option value="">Nobody</option>
            {managers.map((m) => (
              <option key={m.member_id} value={m.member_id}>
                {m.name}
              </option>
            ))}
          </select>
        ))}
      </div>
      <div className="row">
        <button className="btn btn-primary" type="submit" disabled={busy || !name.trim()}>
          {editing ? 'Save changes' : 'Add member'}
        </button>
        {editing && (
          <button className="btn" type="button" onClick={() => onDone(null)}>
            Cancel
          </button>
        )}
      </div>
      <NoticeView notice={notice} />
    </form>
  )
}

const dash = (value: string | null): string => value || '—'

export function TeamDirectory({ profileId, canEdit }: { profileId: string; canEdit: boolean }) {
  const team = usePolled(() => api.team(profileId), `team:${profileId}`, () => null)
  const [editing, setEditing] = useState<TeamMember | null>(null)
  const [removing, setRemoving] = useState<string | null>(null)
  const [saved, setSaved] = useState<Notice | null>(null)
  const removal = useAction(team.reload)
  const members = team.data ?? []
  const names = new Map(members.map((m) => [m.member_id, m.name]))

  function remove(member: TeamMember): void {
    setSaved(null)
    void removal.run(() => api.removeTeamMember(profileId, member.member_id), () => {
      setRemoving(null)
      if (editing?.member_id === member.member_id) setEditing(null)
      return { tone: 'ok', text: `Removed ${member.name} from the team directory.` }
    })
  }

  return (
    <section className="panel" aria-labelledby="team-directory">
      <div className="panel-body stack">
        <h2 id="team-directory" className="connector-title">
          Team directory
        </h2>
        <p className="small muted" style={{ margin: 0 }}>
          Who is who on your team. Planning uses names, addresses and time zones from here.
        </p>
        {canEdit && (
          <MemberForm
            key={editing?.member_id ?? 'new'}
            profileId={profileId}
            members={members}
            editing={editing}
            onDone={(notice) => {
              setSaved(notice)
              setEditing(null)
            }}
            onChanged={team.reload}
          />
        )}
        {team.error && (
          <Callout tone="danger" role="alert">
            {team.error}
          </Callout>
        )}
        {!team.loading && !team.error && members.length === 0 && (
          <p className="small muted">Nobody in the directory yet.{canEdit ? ' Add your first team member above.' : ''}</p>
        )}
        {members.length > 0 && (
          <div className="table-wrap">
            <table aria-label="Team members">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Role</th>
                  <th>Email</th>
                  <th>Handle</th>
                  <th>Time zone</th>
                  <th>Reports to</th>
                  {canEdit && <th>Actions</th>}
                </tr>
              </thead>
              <tbody>
                {hierarchy(members).map(({ member, depth }) => (
                  <tr key={member.member_id}>
                    <td style={{ paddingLeft: depth ? `calc(12px + ${depth * INDENT_PX}px)` : undefined }}>
                      {depth > 0 && <span aria-hidden="true" className="muted">↳ </span>}
                      {member.name}
                    </td>
                    <td>{dash(member.role)}</td>
                    <td>{dash(member.email)}</td>
                    <td className="mono">{dash(member.handle)}</td>
                    <td className="mono">{dash(member.timezone)}</td>
                    <td>{member.reports_to ? dash(names.get(member.reports_to) ?? null) : '—'}</td>
                    {canEdit && (
                      <td>
                        <div className="row">
                          {removing === member.member_id ? (
                            <>
                              <span className="small">Remove {member.name}?</span>
                              <button className="btn" type="button" onClick={() => setRemoving(null)}>
                                Keep
                              </button>
                              <button className="btn btn-danger" type="button" disabled={removal.busy}
                                onClick={() => remove(member)}>
                                Remove
                              </button>
                            </>
                          ) : (
                            <>
                              <button className="btn" type="button" aria-label={`Edit ${member.name}`}
                                onClick={() => {
                                  setSaved(null)
                                  setEditing(member)
                                }}>
                                Edit
                              </button>
                              <button className="btn" type="button" aria-label={`Remove ${member.name}…`}
                                onClick={() => setRemoving(member.member_id)}>
                                Remove…
                              </button>
                            </>
                          )}
                        </div>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <NoticeView notice={saved} />
        <NoticeView notice={removal.notice} />
      </div>
    </section>
  )
}
