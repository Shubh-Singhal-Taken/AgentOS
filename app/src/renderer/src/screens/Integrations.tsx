/**
 * Integrations Hub (SCR-05): which apps are connected, why one is not, the permissions AgentOS asks for, and every
 * tool each app offers with its current risk tier. Admins connect and disconnect Google, Slack and Discord here.
 */
import type { Connector, Profile, ToolInfo } from '../../../shared/api'
import { DiscordControls, GitHubControls, GoogleControls, SlackControls } from '../components/ConnectorControls'
import { Callout, Icon, RiskBadge } from '../components/ui'
import { api } from '../lib/api'
import { usePolled } from '../lib/usePolled'

const REFRESH_MS = 10000
const SIGNING_IN_MS = 1500

const CONTROLS: Partial<Record<string, typeof GoogleControls>> = {
  google: GoogleControls,
  slack: SlackControls,
  discord: DiscordControls,
  github: GitHubControls
}

const HOW_TO_CONNECT: Record<string, string> = {
  web: 'Add TAVILY_API_KEY in Settings → Keys. It works without a restart.'
}

interface CardProps {
  connector: Connector
  tools: ToolInfo[]
  profile: Profile
  onChanged: () => void
}

function ConnectorCard({ connector, tools, profile, onChanged }: CardProps) {
  const isAdmin = profile.role === 'admin'
  const Controls = CONTROLS[connector.name] ?? null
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
        {Controls && connector.can_connect && isAdmin && (
          <Controls connector={connector} profileId={profile.profile_id} onChanged={onChanged} />
        )}
        {Controls && connector.can_connect && !isAdmin && !connector.ready && (
          <span className="small muted">Ask an Admin to connect {connector.label}.</span>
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

function useConnectors(profile: Profile) {
  return usePolled(
    () => api.connectors(profile.profile_id),
    `connectors:${profile.profile_id}`,
    (data) => (data?.some((c) => c.detail.startsWith('Waiting')) ? SIGNING_IN_MS : REFRESH_MS)
  )
}

export function ConnectedApps({ profile }: { profile: Profile }) {
  const connectors = useConnectors(profile)
  return (
    <section className="stack" aria-labelledby="connected-apps">
      <h2 className="connector-title" id="connected-apps">Connected apps</h2>
      {connectors.error && <Callout tone="danger" role="alert">{connectors.error}</Callout>}
      {connectors.loading && <p className="small muted">Checking connections…</p>}
      <div className="connector-grid">
        {(connectors.data ?? []).filter(c => CONTROLS[c.name]).map(c => (
          <ConnectorCard key={c.name} connector={c} profile={profile} tools={[]} onChanged={connectors.reload} />
        ))}
      </div>
    </section>
  )
}

export function Integrations({ profile }: { profile: Profile }) {
  const connectors = useConnectors(profile)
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
            <ConnectorCard
              key={connector.name}
              connector={connector}
              tools={toolsOf(connector.name)}
              profile={profile}
              onChanged={connectors.reload}
            />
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
