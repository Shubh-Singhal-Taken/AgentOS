import { useState } from 'react'
import type { Connector, Profile } from '../../../shared/api'
import { api } from '../lib/api'
import { usePolled } from '../lib/usePolled'

export function SetupChecklist({ profile, connectors }: { profile: Profile; connectors: Connector[] | null }) {
  const key = `setup-dismissed:${profile.profile_id}`
  const [dismissed, setDismissed] = useState(() => localStorage.getItem(key) === 'yes')
  const model = usePolled(api.llmStatus, key + ':model', () => 30000)
  const settings = usePolled(() => api.settings(profile.profile_id), key + ':settings', () => 15000)
  if (dismissed || !model.data || !settings.data || !connectors) return null
  const setup = (action: string) => profile.role === 'admin' ? action : 'Ask an Admin to ' + action.toLowerCase()
  const items = [
    { done: model.data.configured, text: setup('Configure the AI model'), href: '#settings' },
    { done: settings.data.file_scope_chosen, text: setup('Choose file access'), href: '#settings' },
    { done: connectors.some(c => ['google', 'slack', 'discord', 'github'].includes(c.name) && c.ready),
      text: setup('Connect an app'), href: '#settings' },
    { done: settings.data.has_started_run, text: 'Plan and run your first goal', href: '#command' }
  ]
  if (items.every(item => item.done)) return null
  return <section className="panel" aria-labelledby="setup-heading"><div className="panel-body stack">
    <div className="row"><h2 id="setup-heading" className="connector-title">Set up AgentOS</h2>
      <button className="btn" onClick={() => { localStorage.setItem(key, 'yes'); setDismissed(true) }}>Dismiss</button></div>
    <ul className="settings-list">{items.map(item => <li key={item.href + item.text}>
      {item.done ? <span>✓ {item.text}</span> : <a href={item.href}>{item.text}</a>}
    </li>)}</ul>
  </div></section>
}
