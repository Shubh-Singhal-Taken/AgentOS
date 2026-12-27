/**
 * The hotkey overlay: a quick command bar that floats over any app. Goals are planned inside an 'overlay'
 * conversation thread, so a follow-up ("send it to him too") can refer to earlier ones. Nothing runs until the person
 * presses Run; running hides the overlay and opens the run in the main window, where approvals and progress live.
 */
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import type { ApiResult, ContextChip, Profile, Run } from '../../../shared/api'
import { Mark } from '../components/Brand'
import { FailedRun } from '../components/FailedRun'
import { Callout } from '../components/ui'
import { api, describeError, errorMessage } from '../lib/api'
import { PlanPreview } from './PlanPreview'
import { ContextChips } from '../components/ContextChips'

const GOAL_LIMIT = 2000

interface OverlayProps {
  profile: Profile
}

export function Overlay({ profile }: OverlayProps) {
  const [goal, setGoal] = useState('')
  const [answer, setAnswer] = useState('')
  const [isPlanning, setIsPlanning] = useState(false)
  const [run, setRun] = useState<Run | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [isStarting, setIsStarting] = useState(false)
  const [startError, setStartError] = useState<string | null>(null)
  const [chips, setChips] = useState<ContextChip[]>([])
  const threadId = useRef<string | null>(null)
  const contextId = useRef(0)
  const input = useRef<HTMLTextAreaElement>(null)
  const isAuditor = profile.role === 'auditor'

  // The overlay window is reused: every time it is shown again, the cursor goes back to the goal box and the context
  // captured for this summons replaces the last one (a removed chip stays removed until the next summons).
  useEffect(() => {
    let active = true
    const load = (): void => {
      void api
        .overlayContext()
        .then((context) => {
          if (!active || context.id === contextId.current) return
          contextId.current = context.id
          setChips(context.chips)
        })
        .catch(() => undefined) // no context is fine: the overlay works without it
    }
    const refocus = (): void => {
      input.current?.focus()
      load()
    }
    load()
    window.addEventListener('focus', refocus)
    return () => {
      active = false
      window.removeEventListener('focus', refocus)
    }
  }, [])

  async function ensureThread(): Promise<string> {
    if (threadId.current) return threadId.current
    const created = await api.createThread(profile.profile_id, 'overlay')
    if (!created.ok || !created.data) throw new Error(errorMessage(created, 'Could not start a conversation.'))
    threadId.current = created.data.thread_id
    return created.data.thread_id
  }

  async function track(request: () => Promise<ApiResult<Run>>, onSuccess: () => void): Promise<void> {
    setIsPlanning(true)
    setError(null)
    try {
      const result = await request()
      if (result.ok && result.data) {
        setRun(result.data)
        onSuccess()
      } else {
        setError(errorMessage(result, 'The plan could not be created.'))
      }
    } catch (err: unknown) {
      setError(describeError(err))
    } finally {
      setIsPlanning(false)
    }
  }

  function handlePlan(event?: FormEvent): void {
    event?.preventDefault()
    const text = goal.trim()
    if (!text || isPlanning || isAuditor) return
    setRun(null)
    setStartError(null)
    const sent = chips
    const summons = contextId.current
    void track(
      async () => api.submitGoalInThread(profile.profile_id, await ensureThread(), text, sent),
      () => {
        if (contextId.current !== summons) return // summoned again meanwhile: leave the new goal and context alone
        setGoal('')
        setChips([]) // context goes with the goal it was captured for, not with follow-ups
      }
    )
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>): void {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      handlePlan()
    }
  }

  function handleAnswer(event: FormEvent): void {
    event.preventDefault()
    if (!run || !answer.trim() || isPlanning) return
    void track(
      () => api.answerClarification(profile.profile_id, run.run_id, answer),
      () => setAnswer('')
    )
  }

  async function handleRun(planned: Run): Promise<void> {
    setIsStarting(true)
    setStartError(null)
    try {
      const result = await api.startRun(profile.profile_id, planned.run_id)
      if (!result.ok) {
        setStartError(errorMessage(result, 'The plan could not be started.'))
        return
      }
      setRun(null)
      await api.openRun(planned.run_id)
    } catch (err: unknown) {
      setStartError(describeError(err))
    } finally {
      setIsStarting(false)
    }
  }

  function reset(): void {
    setRun(null)
    setError(null)
    setStartError(null)
    input.current?.focus()
  }

  return (
    <main className="overlay" aria-label="AgentOS quick command">
      <form className="overlay-bar" onSubmit={handlePlan}>
        <Mark size={22} className="overlay-mark" />
        <label className="sr-only" htmlFor="overlay-goal">
          What should AgentOS do?
        </label>
        <textarea
          id="overlay-goal"
          ref={input}
          rows={1}
          autoFocus
          maxLength={GOAL_LIMIT}
          value={goal}
          disabled={isAuditor}
          placeholder={isAuditor ? 'Auditors can review runs but cannot submit goals' : 'Ask AgentOS to do something…'}
          onChange={(event) => setGoal(event.target.value)}
          onKeyDown={handleKeyDown}
        />
        <button className="btn btn-primary" type="submit" disabled={isAuditor || isPlanning || !goal.trim()}>
          Plan
        </button>
      </form>
      {!isAuditor && chips.length > 0 && (
        <ContextChips chips={chips} onRemove={(index) => setChips((current) => current.filter((_, i) => i !== index))} />
      )}

      <div className="overlay-body">
        {isPlanning && (
          <div className="overlay-status" role="status" aria-busy="true">
            The Supervisor is drafting a plan…
          </div>
        )}
        {!isPlanning && error && (
          <Callout tone="danger" role="alert">
            {error}
          </Callout>
        )}
        {!isPlanning && run?.status === 'FAILED' && <FailedRun run={run} />}
        {!isPlanning && run?.status === 'CLARIFYING' && (
          <form className="overlay-question" onSubmit={handleAnswer}>
            <label htmlFor="overlay-answer">
              <b>{run.clarifying_question}</b>
            </label>
            <div className="row">
              <input
                id="overlay-answer"
                className="input"
                value={answer}
                maxLength={1000}
                autoFocus
                onChange={(event) => setAnswer(event.target.value)}
              />
              <button className="btn btn-primary" type="submit" disabled={!answer.trim()}>
                Answer
              </button>
            </div>
          </form>
        )}
        {!isPlanning && run?.status === 'PLAN_READY' && (
          <PlanPreview
            run={run}
            canRun={!isAuditor}
            starting={isStarting}
            startError={startError}
            onRun={() => void handleRun(run)}
            onDiscard={reset}
          />
        )}
      </div>

      <footer className="overlay-foot">
        <span>
          <span className="kbd">Enter</span> plan
        </span>
        <span>
          <span className="kbd">Shift+Enter</span> new line
        </span>
        <span>
          <span className="kbd">Esc</span> close
        </span>
        <span className="overlay-promise">Nothing runs until you press Run</span>
      </footer>
    </main>
  )
}
