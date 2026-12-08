/**
 * Admin controls on the Integrations screen: Google (OAuth client file, browser sign-in, disconnect), Slack and Discord
 * (bot token, disconnect). Secrets typed here go to the backend, which checks them and stores them in Windows Credential
 * Manager; they are never shown again.
 */
import { useState, type FormEvent } from 'react'
import type { ApiResult, Connector } from '../../../shared/api'
import { api } from '../lib/api'
import { NoticeView, useAction } from './useAction'

interface ControlsProps {
  connector: Connector
  profileId: string
  onChanged: () => void
}

function DisconnectButton({ label, busy, onConfirm }: { label: string; busy: boolean; onConfirm: () => void }) {
  const [confirming, setConfirming] = useState(false)
  if (!confirming) {
    return (
      <button className="btn" type="button" disabled={busy} onClick={() => setConfirming(true)}>
        Disconnect
      </button>
    )
  }
  return (
    <div className="row">
      <span className="small">{label}</span>
      <button className="btn" type="button" onClick={() => setConfirming(false)}>
        Keep connected
      </button>
      <button
        className="btn btn-danger"
        type="button"
        disabled={busy}
        onClick={() => {
          setConfirming(false)
          onConfirm()
        }}
      >
        Disconnect
      </button>
    </div>
  )
}

export function GoogleControls({ connector, profileId, onChanged }: ControlsProps) {
  const [path, setPath] = useState(connector.client_path ?? '')
  const { busy, notice, run } = useAction(onChanged)
  const waiting = connector.detail.startsWith('Waiting')

  function saveClient(event: FormEvent): void {
    event.preventDefault()
    void run(() => api.setGoogleClient(profileId, path.trim()), () => ({
      tone: 'ok',
      text: 'Client file saved. Now sign in with your test Google account.'
    }))
  }

  return (
    <div className="stack connector-controls">
      {connector.scopes && (
        <p className="small muted" style={{ margin: 0 }}>
          AgentOS asks Google for: {connector.scopes.join(', ')}. Sending and invitations still wait for your approval.
        </p>
      )}
      {!connector.ready && (
        <form className="stack" style={{ gap: 6 }} onSubmit={saveClient}>
          <label className="small" htmlFor="google-client">
            OAuth client file (Desktop app JSON)
          </label>
          <div className="row">
            <input
              id="google-client"
              className="input mono"
              style={{ flex: 1, minWidth: 240 }}
              placeholder="D:\Keys\client_secret_….json"
              value={path}
              onChange={(event) => setPath(event.target.value)}
            />
            <button className="btn" type="submit" disabled={busy || !path.trim()}>
              Save
            </button>
          </div>
          <span className="small muted">
            Google Cloud → APIs &amp; Services → Credentials → Create credentials → OAuth client ID → Desktop app →
            Download JSON. Enable the Gmail API and Google Calendar API, and add your test account as a test user.
          </span>
        </form>
      )}
      <div className="row">
        {!connector.ready && (
          <button
            className="btn btn-primary"
            type="button"
            disabled={busy || waiting || !connector.client_path}
            onClick={() =>
              void run(() => api.connectGoogle(profileId), () => ({
                tone: 'info',
                text: 'A browser window opened. Sign in with your test Google account and allow every permission; this card updates when you finish.'
              }))
            }
          >
            {waiting ? 'Waiting for sign-in…' : connector.account ? 'Reconnect Google' : 'Sign in with Google'}
          </button>
        )}
        {connector.ready && (
          <DisconnectButton
            label="Sign AgentOS out of Google?"
            busy={busy}
            onConfirm={() =>
              void run(() => api.disconnectGoogle(profileId), (data) => ({
                tone: data.note ? 'info' : 'ok',
                text: data.note ?? 'Google disconnected and the sign-in revoked.'
              }))
            }
          />
        )}
      </div>
      <NoticeView notice={notice} />
    </div>
  )
}

/** How one bot-token app (Slack, Discord) is connected and disconnected. */
interface TokenConfig<T> {
  id: string
  app: string
  label: string
  placeholder: string
  help: string
  disconnectLabel: string
  disconnected: string
  connect: (profileId: string, token: string) => Promise<ApiResult<T>>
  connected: (data: T) => string
  disconnect: (profileId: string) => Promise<ApiResult<{ note: string | null }>>
}

const MIN_TOKEN_LENGTH = 20

const SLACK: TokenConfig<{ bot: string; team: string; private_channels: boolean }> = {
  id: 'slack',
  app: 'Slack',
  label: 'Bot User OAuth Token',
  placeholder: 'xoxb-…',
  help:
    'api.slack.com/apps → Create New App → From a manifest → paste docs/testing/slack-app-manifest.json → Install to ' +
    'Workspace. Copy the Bot User OAuth Token from OAuth & Permissions, then type /invite @AgentOS in each channel ' +
    'AgentOS should read or post in.',
  disconnectLabel: 'Revoke the token and remove it from this PC? To connect again, reinstall the app in Slack.',
  disconnected: 'Slack disconnected and the token revoked.',
  connect: (profileId, token) => api.connectSlack(profileId, token),
  connected: (data) =>
    `Connected to ${data.team} as @${data.bot}.` +
    (data.private_channels ? '' : ' Private channels are off: the app has no groups:read and groups:history scopes.'),
  disconnect: (profileId) => api.disconnectSlack(profileId)
}

const DISCORD: TokenConfig<{ bot: string }> = {
  id: 'discord',
  app: 'Discord',
  label: 'Bot token',
  placeholder: 'Paste the token from the Developer Portal',
  help:
    'Developer Portal → your application → Bot → Reset Token. Turn on Message Content Intent, then invite the bot to ' +
    'your test server with View Channel, Read Message History and Send Messages.',
  disconnectLabel: 'Remove the bot token from this PC?',
  disconnected: 'Discord disconnected.',
  connect: (profileId, token) => api.connectDiscord(profileId, token),
  connected: (data) => `Connected as ${data.bot}.`,
  disconnect: (profileId) => api.disconnectDiscord(profileId)
}

function TokenControls<T>({ connector, profileId, onChanged, config }: ControlsProps & { config: TokenConfig<T> }) {
  const [token, setToken] = useState('')
  const { busy, notice, run } = useAction(onChanged)
  const scopes = connector.scopes && (
    <p className="small muted" style={{ margin: 0 }}>
      AgentOS asks {config.app} for: {connector.scopes.join(', ')}.
    </p>
  )

  function connect(event: FormEvent): void {
    event.preventDefault()
    const value = token.trim()
    setToken('')
    void run(() => config.connect(profileId, value), (data) => ({ tone: 'ok', text: config.connected(data) }))
  }

  if (connector.ready) {
    return (
      <div className="stack connector-controls">
        {scopes}
        <DisconnectButton
          label={config.disconnectLabel}
          busy={busy}
          onConfirm={() =>
            void run(() => config.disconnect(profileId), (data) => ({
              tone: data.note ? 'info' : 'ok',
              text: data.note ?? config.disconnected
            }))
          }
        />
        <NoticeView notice={notice} />
      </div>
    )
  }
  return (
    <form className="stack connector-controls" style={{ gap: 6 }} onSubmit={connect}>
      {scopes}
      <label className="small" htmlFor={`${config.id}-token`}>
        {config.label}
      </label>
      <div className="row">
        <input
          id={`${config.id}-token`}
          className="input mono"
          style={{ flex: 1, minWidth: 240 }}
          type="password"
          autoComplete="off"
          spellCheck={false}
          placeholder={config.placeholder}
          value={token}
          onChange={(event) => setToken(event.target.value)}
        />
        <button className="btn btn-primary" type="submit" disabled={busy || token.trim().length < MIN_TOKEN_LENGTH}>
          {busy ? 'Checking…' : 'Connect'}
        </button>
      </div>
      <span className="small muted">{config.help}</span>
      <NoticeView notice={notice} />
    </form>
  )
}

export function GitHubControls({ connector, profileId, onChanged }: ControlsProps) {
  const { busy, notice, run } = useAction(onChanged)
  if (connector.ready) {
    return (
      <div className="stack connector-controls">
        <DisconnectButton
          label="Remove the GitHub sign-in from this PC?"
          busy={busy}
          onConfirm={() =>
            void run(() => api.disconnectGitHub(profileId), (data) => ({ tone: 'info', text: data.note ?? 'Disconnected.' }))
          }
        />
        <NoticeView notice={notice} />
      </div>
    )
  }
  return (
    <div className="stack connector-controls">
      {connector.user_code ? (
        <div className="stack" style={{ gap: 4 }}>
          <span className="small">
            Open <span className="mono">{connector.verification_uri}</span> in your browser and enter this code:
          </span>
          <span className="mono" style={{ fontSize: 22, letterSpacing: '0.08em' }}>
            {connector.user_code}
          </span>
          <span className="small muted">This card updates when you finish. AgentOS asks only for public repositories.</span>
        </div>
      ) : (
        <div className="row">
          <button
            className="btn btn-primary"
            type="button"
            disabled={busy}
            onClick={() => void run(() => api.connectGitHub(profileId), () => null)}
          >
            Sign in with GitHub
          </button>
          <span className="small muted">Needs GITHUB_CLIENT_ID in Settings → Keys (an OAuth App with Device Flow on).</span>
        </div>
      )}
      <NoticeView notice={notice} />
    </div>
  )
}

export function SlackControls(props: ControlsProps) {
  return <TokenControls {...props} config={SLACK} />
}

export function DiscordControls(props: ControlsProps) {
  return <TokenControls {...props} config={DISCORD} />
}
