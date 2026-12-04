/**
 * Admin controls on the Integrations screen: Google (OAuth client file, browser sign-in, disconnect) and Discord (bot
 * token, disconnect). Secrets typed here go to the backend, which checks them and stores them in Windows Credential
 * Manager; they are never shown again.
 */
import { useState, type FormEvent } from 'react'
import type { ApiResult, Connector } from '../../../shared/api'
import { api, describeError, errorMessage } from '../lib/api'
import { Callout } from './ui'

interface Notice {
  tone: 'ok' | 'info' | 'danger'
  text: string
}

interface ControlsProps {
  connector: Connector
  profileId: string
  onChanged: () => void
}

function useAction(onChanged: () => void) {
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<Notice | null>(null)

  async function run<T>(request: () => Promise<ApiResult<T>>, success: (data: T) => Notice | null): Promise<boolean> {
    setBusy(true)
    setNotice(null)
    try {
      const result = await request()
      if (result.ok && result.data !== undefined) {
        setNotice(success(result.data))
        return true
      }
      setNotice({ tone: 'danger', text: errorMessage(result, 'That did not work.') })
      return false
    } catch (error: unknown) {
      setNotice({ tone: 'danger', text: describeError(error) })
      return false
    } finally {
      setBusy(false)
      onChanged()
    }
  }

  return { busy, notice, run }
}

function NoticeView({ notice }: { notice: Notice | null }) {
  if (!notice) return null
  return (
    <Callout tone={notice.tone} role={notice.tone === 'danger' ? 'alert' : 'status'}>
      {notice.text}
    </Callout>
  )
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

export function DiscordControls({ connector, profileId, onChanged }: ControlsProps) {
  const [token, setToken] = useState('')
  const { busy, notice, run } = useAction(onChanged)

  function connect(event: FormEvent): void {
    event.preventDefault()
    const value = token.trim()
    setToken('')
    void run(() => api.connectDiscord(profileId, value), (data) => ({ tone: 'ok', text: `Connected as ${data.bot}.` }))
  }

  if (connector.ready) {
    return (
      <div className="stack connector-controls">
        <DisconnectButton
          label="Remove the bot token from this PC?"
          busy={busy}
          onConfirm={() =>
            void run(() => api.disconnectDiscord(profileId), (data) => ({
              tone: data.note ? 'info' : 'ok',
              text: data.note ?? 'Discord disconnected.'
            }))
          }
        />
        <NoticeView notice={notice} />
      </div>
    )
  }
  return (
    <form className="stack connector-controls" style={{ gap: 6 }} onSubmit={connect}>
      <label className="small" htmlFor="discord-token">
        Bot token
      </label>
      <div className="row">
        <input
          id="discord-token"
          className="input mono"
          style={{ flex: 1, minWidth: 240 }}
          type="password"
          autoComplete="off"
          spellCheck={false}
          placeholder="Paste the token from the Developer Portal"
          value={token}
          onChange={(event) => setToken(event.target.value)}
        />
        <button className="btn btn-primary" type="submit" disabled={busy || token.trim().length < 20}>
          {busy ? 'Checking…' : 'Connect'}
        </button>
      </div>
      <span className="small muted">
        Developer Portal → your application → Bot → Reset Token. Turn on Message Content Intent, then invite the bot to
        your test server with View Channel, Read Message History and Send Messages.
      </span>
      <NoticeView notice={notice} />
    </form>
  )
}
