import { useEffect, useState } from 'react'

type BackendStatus =
  | { state: 'checking' }
  | { state: 'connected'; version: string }
  | { state: 'unreachable'; reason: string }

function describeStatus(status: BackendStatus): string {
  if (status.state === 'checking') return 'Checking backend…'
  if (status.state === 'connected') return `Backend connected · v${status.version}`
  return 'Backend unreachable'
}

export default function App() {
  const [status, setStatus] = useState<BackendStatus>({ state: 'checking' })

  useEffect(() => {
    let isActive = true
    window.agentos
      .health()
      .then((result) => {
        if (!isActive) return
        if (result.ok && result.data) setStatus({ state: 'connected', version: result.data.version })
        else setStatus({ state: 'unreachable', reason: result.error?.message ?? 'No response from the backend.' })
      })
      .catch((error: unknown) => {
        if (isActive) setStatus({ state: 'unreachable', reason: error instanceof Error ? error.message : String(error) })
      })
    return () => {
      isActive = false
    }
  }, [])

  return (
    <main className="boot">
      <header className="boot__brand">
        <span className="boot__mark" aria-hidden="true">
          A
        </span>
        <h1>AgentOS</h1>
      </header>
      <p className={`status status--${status.state}`} role="status" aria-live="polite">
        <span className="status__dot" aria-hidden="true" />
        {describeStatus(status)}
      </p>
      {status.state === 'unreachable' && <p className="boot__reason">{status.reason}</p>}
    </main>
  )
}
