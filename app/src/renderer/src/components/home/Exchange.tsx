/**
 * One exchange in a Home conversation: the person's goal, then AgentOS's side of it. The agent side follows the run
 * through its stages: planning, a clarifying question, the plan (nothing runs until Run is pressed), live progress,
 * approvals, and the result. When the run ends, its outcome is recorded once as an agent turn in the thread.
 */
import { useEffect, useRef, useState, type ReactNode } from 'react'
import type { ApiResult, Profile, Run } from '../../../../shared/api'
import { PlanPreview } from '../../screens/PlanPreview'
import { Mark } from '../Brand'
import { runStatusLabel } from '../status'
import { Callout, Icon } from '../ui'
import { api, describeError, errorMessage, TERMINAL_STATUSES } from '../../lib/api'
import { InlineApprovals } from './InlineApprovals'
import { ClarifyForm, RunOutcome, RunProgress } from './RunParts'
import { useRunWatch } from './useRunWatch'

export function UserBubble({ text, usedContext }: { text: string; usedContext: boolean }) {
  return (
    <div className="home-user">
      <p className="home-bubble">{text}</p>
      {usedContext && (
        <span className="home-context-note small">
          <Icon name="chat" />
          Using this conversation’s context
        </span>
      )}
    </div>
  )
}

/** AgentOS's side of an exchange, signed with the mark. */
export function AgentTurn({ children, busy = false }: { children: ReactNode; busy?: boolean }) {
  return (
    <div className="home-agent" aria-busy={busy || undefined}>
      <span className="home-agent-sign" aria-hidden="true">
        <Mark size={18} />
      </span>
      <div className="home-agent-body">{children}</div>
    </div>
  )
}

export function StatusLine({ children }: { children: ReactNode }) {
  return (
    <p className="home-status">
      <span className="home-status-dot" aria-hidden="true" />
      {children}
    </p>
  )
}

/** A recorded reply from an earlier visit. */
export function AgentReply({ text, runId }: { text: string; runId: string | null }) {
  return (
    <AgentTurn>
      <p className="home-reply">{text}</p>
      {runId && (
        <a className="small home-progress-link" href={`#workspace/${runId}`}>
          Open this run
        </a>
      )}
    </AgentTurn>
  )
}

interface LiveExchangeProps {
  profile: Profile
  threadId: string
  runId: string
  initialRun: Run | null
  pollMs: number
  announce: (text: string) => void
  recordOutcome: (threadId: string, run: Run) => Promise<string | null>
}

/** Start the run or answer its question; the result replaces the shown run, and an error is kept for display. */
function useRunActions(profileId: string, setRun: (run: Run) => void) {
  const [busy, setBusy] = useState<'start' | 'answer' | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  async function act(kind: 'start' | 'answer', request: () => Promise<ApiResult<Run>>): Promise<void> {
    setBusy(kind)
    setActionError(null)
    try {
      const result = await request()
      if (result.ok && result.data) setRun(result.data)
      else setActionError(errorMessage(result, kind === 'start' ? 'The plan could not be started.' : 'The answer was not taken.'))
    } catch (error: unknown) {
      setActionError(describeError(error))
    } finally {
      setBusy(null)
    }
  }

  return {
    busy,
    actionError,
    start: (runId: string) => act('start', () => api.startRun(profileId, runId)),
    answer: (runId: string, text: string) => act('answer', () => api.answerClarification(profileId, runId, text))
  }
}

export function LiveExchange({ profile, threadId, runId, initialRun, pollMs, announce, recordOutcome }: LiveExchangeProps) {
  const watch = useRunWatch(profile.profile_id, runId, initialRun, pollMs)
  const actions = useRunActions(profile.profile_id, watch.setRun)
  const [discarded, setDiscarded] = useState(false)
  const [recordError, setRecordError] = useState<string | null>(null)
  const { run } = watch
  const status = run?.status ?? null
  const isAuditor = profile.role === 'auditor'
  const recordRef = useRef(recordOutcome)
  recordRef.current = recordOutcome

  // Waiting for approval is announced by the approval itself, with what it is for.
  useEffect(() => {
    if (status && status !== 'WAITING_FOR_APPROVAL') announce(runStatusLabel(status))
  }, [status, announce])

  // The run has ended: record its outcome in the conversation (recordOutcome itself makes sure it happens once).
  useEffect(() => {
    if (!run || !TERMINAL_STATUSES.has(run.status)) return
    let cancelled = false
    void recordRef.current(threadId, run).then((error) => {
      if (!cancelled) setRecordError(error)
    })
    return () => {
      cancelled = true
    }
    // Keyed on the status, not the run object: only a change of status can end a run, and later refreshes of the same
    // ended run need no new record.
  }, [threadId, run?.run_id, status])

  if (!run) {
    return (
      <AgentTurn busy={!watch.error}>
        {watch.error ? (
          <Callout tone="danger" role="alert">
            {watch.error}
            <button className="btn" type="button" onClick={watch.refresh}>
              Try again
            </button>
          </Callout>
        ) : (
          <StatusLine>Loading this run…</StatusLine>
        )}
      </AgentTurn>
    )
  }

  const planning = actions.busy === 'answer' || run.status === 'PLANNING' || run.status === 'CREATED'
  return (
    <AgentTurn busy={planning}>
      {planning && <StatusLine>Planning…</StatusLine>}
      {!planning && run.status === 'CLARIFYING' && run.clarifying_question && (
        <ClarifyForm
          question={run.clarifying_question}
          busy={actions.busy !== null || isAuditor}
          onAnswer={(text) => void actions.answer(run.run_id, text)}
        />
      )}
      {run.status === 'PLAN_READY' &&
        (discarded ? (
          <p className="small muted home-reply">Plan put aside. Nothing ran.</p>
        ) : (
          <PlanPreview
            run={run}
            canRun={!isAuditor}
            starting={actions.busy === 'start'}
            startError={actions.actionError}
            onRun={() => void actions.start(run.run_id)}
            onDiscard={() => setDiscarded(true)}
          />
        ))}
      {actions.actionError && run.status !== 'PLAN_READY' && (
        <Callout tone="danger" role="alert">
          {actions.actionError}
        </Callout>
      )}
      {run.steps.length > 0 && !TERMINAL_STATUSES.has(run.status) && run.status !== 'PLAN_READY' && (
        <RunProgress run={run} />
      )}
      {run.status === 'WAITING_FOR_APPROVAL' && (
        <InlineApprovals approvals={watch.approvals} profile={profile} onDecided={watch.refresh} announce={announce} />
      )}
      {watch.error && (
        <Callout tone="warn" role="status">
          Lost touch with this run: {watch.error} Checking again shortly.
        </Callout>
      )}
      {TERMINAL_STATUSES.has(run.status) && (
        <RunOutcome run={run} profileId={profile.profile_id} canRate={!isAuditor && run.profile_id === profile.profile_id} />
      )}
      {recordError && (
        <span className="small muted">This result was not saved to the conversation: {recordError}</span>
      )}
    </AgentTurn>
  )
}
