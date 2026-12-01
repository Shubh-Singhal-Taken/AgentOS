/**
 * Integrations (SCR-05), status view: which apps are connected, why one is not, and every tool each app offers with
 * its current risk tier. Connecting Google and Discord from this screen arrives with those connectors (Day 3).
 */
import type { Connector, Profile, ToolInfo } from '../../../shared/api'
import { Callout, Icon, RiskBadge } from '../components/ui'
import { api } from '../lib/api'
import { usePolled } from '../lib/usePolled'

const REFRESH_MS = 10000

const HOW_TO_CONNECT: Record<string, string> = {
  web: 'Put the key in backend/.env and restart AgentOS. A Settings field for keys arrives on Day 4.',
  google: 'Google sign-in (Gmail and Calendar) arrives in the Day 3 build.',
  discord: 'Discord (bot token) arrives in the Day 3 build.',
  github: 'GitHub (device sign-in) arrives in the Day 4 build.'
}

function ConnectorCard({ connector, tools }: { connector: Connector; tools: ToolInfo[] }) {
  return (
    <article className="panel" aria-labelledby={`connector-${connector.name}`}>
      <div className="panel-body">
        <div className="row">
          <h2 id={`connector-${connector.name}`} className="connector-title">
            {connector.label}
          </h2>
          <span style={{ flex: 1 }} />
          <span className={`pill ${connector.ready ? 'st-succeeded' : 'st-pending'}`}>
            <Icon name={connector.ready ? 'check' : 'x'} />
            {connector.ready ? 'Connected' : 'Not connected'}
          </span>
        </div>
        {connector.detail && <span className="small muted">{connector.detail}</span>}
        {!connector.ready && HOW_TO_CONNECT[connector.name] && (
          <span className="small">{HOW_TO_CONNECT[connector.name]}</span>
        )}
        {tools.length > 0 && (
          <ul className="tool-list">
            {tools.map((tool) => (
              <li key={tool.name}>
                <span className="stack" style={{ gap: 0, minWidth: 0 }}>
                  <span className="mono">{tool.name}</span>
                  <span className="small muted">{tool.description}</span>
                </span>
                <RiskBadge tier={tool.risk} />
              </li>
            ))}
          </ul>
        )}
      </div>
    </article>
  )
}

export function Integrations({ profile }: { profile: Profile }) {
  const connectors = usePolled(
    () => api.connectors(profile.profile_id),
    `connectors:${profile.profile_id}`,
    () => REFRESH_MS
  )
  const tools = usePolled(() => api.tools(), 'tools', () => null)
  const toolsOf = (name: string): ToolInfo[] => (tools.data ?? []).filter((t) => t.connector === name)

  return (
    <>
      <div className="screen-head">
        <div>
          <h1 className="screen-title">Integrations</h1>
          <p className="screen-sub" style={{ margin: 0 }}>
            The apps AgentOS can act in, and the risk tier of every action. A plan that needs an app that is not
            connected cannot run until it is connected.
          </p>
        </div>
      </div>
      {connectors.error && (
        <Callout tone="danger" role="alert">
          {connectors.error}
        </Callout>
      )}
      {connectors.loading ? (
        <div className="panel" aria-busy="true">
          <div className="panel-body">
            <div className="skeleton w80" />
            <div className="skeleton w60" />
          </div>
        </div>
      ) : (
        <div className="connector-grid">
          {(connectors.data ?? []).map((connector) => (
            <ConnectorCard key={connector.name} connector={connector} tools={toolsOf(connector.name)} />
          ))}
        </div>
      )}
      <p className="small muted" style={{ margin: 0 }}>
        High-impact actions always wait for your approval of the exact payload. Policy can raise a tier, never lower
        it.
      </p>
    </>
  )
}
