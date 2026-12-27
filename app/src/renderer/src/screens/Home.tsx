/**
 * Home: the everyday way to use AgentOS, as a conversation. Say what you need; AgentOS plans it inside a conversation
 * thread (so follow-ups can refer to earlier goals), asks a question if it must, shows the plan, runs it only when you
 * press Run, asks for approval inline before anything is sent, and reports the result. The open conversation is kept in
 * the URL (#home/<thread id>) so it survives a reload. The Control room screens show the same runs in full detail.
 */
import { useCallback, useRef, useState } from 'react'
import type { LlmStatus, Profile } from '../../../shared/api'
import { navigate } from '../components/Shell'
import { Callout } from '../components/ui'
import { BriefCard } from '../components/home/BriefCard'
import { Composer } from '../components/home/Composer'
import { EmptyState } from '../components/home/EmptyState'
import { AgentReply, AgentTurn, LiveExchange, StatusLine, UserBubble } from '../components/home/Exchange'
import { ThreadList } from '../components/home/ThreadList'
import { RUN_POLL_MS, type Entry } from '../components/home/model'
import { useConversation, type Conversation } from '../components/home/useConversation'
import { WeekStrip } from '../components/home/WeekStrip'
import { api } from '../lib/api'
import { usePolled } from '../lib/usePolled'

/** The backend's maximum. Overlay conversations share the list and are filtered out here (the API has no filter). */
const THREAD_LIST_LIMIT = 100
const QUOTE_CHARS = 60
const AUDITOR_NOTE = 'Auditors can read conversations but cannot ask AgentOS to do anything.'

interface HomeProps {
  profile: Profile
  llm: LlmStatus | null
  /** The open conversation, from #home/<thread id>; null for a new one. */
  threadId: string | null
  /** How often a run in progress is checked. Tests shorten it. */
  pollMs?: number
}

interface LogProps {
  conversation: Conversation
  profile: Profile
  pollMs: number
  announce: (text: string) => void
}

function EntryView({ entry, conversation, profile, pollMs, announce }: LogProps & { entry: Entry }) {
  if (entry.kind === 'agent') return <AgentReply text={entry.text} runId={entry.runId} />
  if (entry.kind === 'pending') {
    return (
      <>
        <UserBubble text={entry.text} usedContext={entry.usedContext} />
        <AgentTurn busy>
          <StatusLine>Planning…</StatusLine>
        </AgentTurn>
      </>
    )
  }
  const threadId = conversation.threadId
  return (
    <>
      <UserBubble text={entry.text} usedContext={entry.usedContext} />
      {entry.live && entry.runId && threadId && (
        <LiveExchange
          profile={profile}
          threadId={threadId}
          runId={entry.runId}
          initialRun={entry.initialRun}
          pollMs={pollMs}
          announce={announce}
          recordOutcome={conversation.recordOutcome}
        />
      )}
    </>
  )
}

function ConversationLog(props: LogProps) {
  const { conversation } = props
  if (conversation.loading) {
    return (
      <div className="home-log" aria-busy="true">
        <div className="skeleton w60" />
        <div className="skeleton w80" />
      </div>
    )
  }
  return (
    <div className="home-log">
      <h1 className="sr-only">Conversation</h1>
      {conversation.entries.map((entry) => (
        <div key={entry.key} className="home-entry">
          <EntryView entry={entry} {...props} />
        </div>
      ))}
    </div>
  )
}

export function Home({ profile, llm, threadId, pollMs = RUN_POLL_MS }: HomeProps) {
  const profileId = profile.profile_id
  const isAuditor = profile.role === 'auditor'
  const conversation = useConversation(profile, threadId)
  const threads = usePolled(() => api.listThreads(profileId, THREAD_LIST_LIMIT), `home-threads:${profileId}`, () => null)
  const suggestions = usePolled(() => api.recommendations(profileId), `home-suggest:${profileId}`, () => null)
  const [draft, setDraft] = useState('')
  const [sendError, setSendError] = useState<string | null>(null)
  const [announcement, setAnnouncement] = useState('')
  const composerRef = useRef<HTMLTextAreaElement>(null)
  const announce = useCallback((text: string): void => setAnnouncement(text), [])
  const isEmpty = !conversation.loading && conversation.entries.length === 0

  async function handleSend(text: string): Promise<void> {
    setSendError(null)
    setDraft('')
    announce('Planning…')
    composerRef.current?.focus()
    const result = await conversation.send(text)
    if (result.ok) {
      threads.reload()
    } else if (result.stale) {
      // Another conversation is open now: say what was not sent, but do not put it in this conversation's box.
      const quote = text.length > QUOTE_CHARS ? `${text.slice(0, QUOTE_CHARS - 1)}…` : text
      setSendError(`“${quote}” was not sent: ${result.error}`)
      threads.reload()
    } else {
      setSendError(result.error)
      announce(`Not sent: ${result.error}`)
      // Give the text back so it can be sent again, unless something new was typed meanwhile.
      setDraft((current) => (current.trim() ? current : text))
    }
    composerRef.current?.focus()
  }

  function pick(goal: string): void {
    setDraft(goal)
    composerRef.current?.focus()
  }

  /** Open a conversation the same way the list's links do: through the #home/<thread id> route. */
  function openThread(id: string): void {
    setSendError(null)
    threads.reload()
    navigate('home', id)
  }

  function startNew(): void {
    setSendError(null)
    navigate('home')
    composerRef.current?.focus()
  }

  return (
    <div className="home">
      <ThreadList
        threads={threads.data}
        error={threads.error}
        activeId={conversation.threadId}
        canStart={!isAuditor}
        onNew={startNew}
      />
      <section className="home-main" aria-label="Conversation with AgentOS">
        {llm && !llm.configured && (
          <Callout tone="warn">
            <b>The AI model is not ready.</b>
            <span className="small">
              {llm.problem ?? `${llm.label} is selected but not set up.`} Open{' '}
              <a href="#settings">Settings &amp; Governance</a> to finish setting it up.
            </span>
          </Callout>
        )}
        {conversation.loadError ? (
          <Callout tone="danger" role="alert">
            <b>This conversation could not be opened.</b>
            <span className="small">{conversation.loadError}</span>
            <div className="row">
              <button className="btn" type="button" onClick={conversation.retryLoad}>
                Try again
              </button>
              {!isAuditor && (
                <button className="btn" type="button" onClick={startNew}>
                  Start a new conversation
                </button>
              )}
            </div>
          </Callout>
        ) : isEmpty ? (
          <EmptyState
            displayName={profile.display_name}
            recommendations={suggestions.error ? [] : suggestions.data}
            canSubmit={!isAuditor}
            onPick={pick}
            week={<WeekStrip profileId={profileId} />}
            brief={
              isAuditor ? null : (
                <BriefCard profileId={profileId} onOpenThread={openThread} onThreadsChanged={threads.reload} />
              )
            }
          />
        ) : (
          <ConversationLog conversation={conversation} profile={profile} pollMs={pollMs} announce={announce} />
        )}
        <div className="home-dock">
          {sendError && (
            <Callout tone="danger" role="alert">
              {sendError}
            </Callout>
          )}
          <Composer
            value={draft}
            onChange={setDraft}
            onSend={(text) => void handleSend(text)}
            sending={conversation.sending || conversation.loading || conversation.loadError !== null}
            disabledReason={isAuditor ? AUDITOR_NOTE : null}
            inputRef={composerRef}
          />
        </div>
      </section>
      <div className="sr-only" role="status" aria-live="polite">
        {announcement}
      </div>
    </div>
  )
}
