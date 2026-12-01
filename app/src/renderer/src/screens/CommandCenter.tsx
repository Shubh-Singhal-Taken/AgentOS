/** Command Center (SCR-02): state a goal, answer a clarifying question if asked, review the validated plan. */
import { useState, type FormEvent, type KeyboardEvent } from 'react'
import type { ApiResult, LlmStatus, Profile, Run } from '../../../shared/api'
import { navigate } from '../components/Shell'
import { Callout } from '../components/ui'
import { api, describeError, errorMessage } from '../lib/api'
import { PlanPreview } from './PlanPreview'

const GOAL_LIMIT = 2000
const EXAMPLES = [
  'Summarise what changed in #atlas-dev this week and the notes in my Q3 folder',
  'Set up a 30-minute Project Atlas sync with Alex and Sam next week, email them the agenda and post it in #atlas-dev',
  'Find this week’s unread client emails and draft short replies'
]

type Phase = 'idle' | 'planning' | 'done'

interface CommandCenterProps {
  profile: Profile
  llm: LlmStatus | null
}

function FailedRun({ run }: { run: Run }) {
  if (run.error_class === 'llm_unavailable') {
    return (
      <Callout tone="danger" role="alert">
        <b>The AI model could not make a plan.</b> Nothing was run or sent.
        <span className="small">{run.errors[0]}</span>
      </Callout>
    )
  }
  return (
    <Callout tone="danger" role="alert">
      <b>AgentOS could not build a valid plan for this goal.</b> Nothing was run. Rephrase the goal and try again.
      <details className="small">
        <summary>Why the plan was rejected</summary>
        <ul>
          {run.errors.map((e) => (
            <li key={e}>{e}</li>
          ))}
        </ul>
      </details>
    </Callout>
  )
}

export function CommandCenter({ profile, llm }: CommandCenterProps) {
  const [goal, setGoal] = useState('')
  const [answer, setAnswer] = useState('')
  const [phase, setPhase] = useState<Phase>('idle')
  const [run, setRun] = useState<Run | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [starting, setStarting] = useState(false)
  const [startError, setStartError] = useState<string | null>(null)
  const isAuditor = profile.role === 'auditor'
  const isBusy = phase === 'planning'

  async function track(request: Promise<ApiResult<Run>>): Promise<void> {
    setPhase('planning')
    setError(null)
    try {
      const result = await request
      if (result.ok && result.data) {
        setRun(result.data)
        setAnswer('')
      } else {
        setError(errorMessage(result, 'The plan could not be created.'))
      }
    } catch (err: unknown) {
      setError(describeError(err))
    } finally {
      setPhase('done')
    }
  }

  function handlePlan(event?: FormEvent): void {
    event?.preventDefault()
    if (!goal.trim() || isBusy || isAuditor) return
    setRun(null)
    void track(api.submitGoal(profile.profile_id, goal))
  }

  function handleAnswer(event: FormEvent): void {
    event.preventDefault()
    if (!run || !answer.trim() || isBusy) return
    void track(api.answerClarification(profile.profile_id, run.run_id, answer))
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>): void {
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) handlePlan()
  }

  async function handleRun(planned: Run): Promise<void> {
    setStarting(true)
    setStartError(null)
    try {
      const result = await api.startRun(profile.profile_id, planned.run_id)
      if (result.ok) navigate('workspace', planned.run_id)
      else setStartError(errorMessage(result, 'The plan could not be started.'))
    } catch (err: unknown) {
      setStartError(describeError(err))
    } finally {
      setStarting(false)
    }
  }

  function reset(): void {
    setRun(null)
    setError(null)
    setStartError(null)
    setPhase('idle')
  }

  return (
    <>
      <div className="screen-head">
        <div>
          <h1 className="screen-title">Command Center</h1>
          <p className="screen-sub" style={{ margin: 0 }}>
            Describe the outcome you want. AgentOS shows the plan before anything runs.
          </p>
        </div>
      </div>
      <div className="stack command">
        {isAuditor && <Callout tone="info">Auditors can review runs and the audit log, but cannot submit goals.</Callout>}
        {llm && !llm.configured && (
          <Callout tone="warn">
            <b>The AI model is not ready.</b>
            <span className="small">
              {llm.problem ?? `${llm.label} is selected but ${llm.key_name} is not set.`} Restart AgentOS after changing{' '}
              <span className="mono">backend/.env</span>. Planning will not work until then.
            </span>
          </Callout>
        )}
        <form className="composer" onSubmit={handlePlan}>
          <label className="sr-only" htmlFor="goal">
            Goal
          </label>
          <textarea
            id="goal"
            rows={3}
            maxLength={GOAL_LIMIT}
            value={goal}
            disabled={isAuditor}
            onChange={(event) => setGoal(event.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Describe a goal, e.g. Summarise #atlas-dev from this week"
          />
          <div className="composer-foot">
            <span className="small muted num">
              {goal.length} / {GOAL_LIMIT}
            </span>
            <span style={{ flex: 1 }} />
            <button className="btn" type="button" disabled={isAuditor || isBusy} onClick={() => setGoal('')}>
              Clear
            </button>
            <button className="btn btn-primary" type="submit" disabled={isAuditor || isBusy || !goal.trim()}>
              Plan <span className="kbd">Ctrl+Enter</span>
            </button>
          </div>
          {llm?.privacy_note && <p className="small muted privacy">{llm.privacy_note}</p>}
        </form>

        {isBusy && (
          <div className="panel live" role="status" aria-busy="true">
            <div className="panel-body">
              <b>The Supervisor is reading your goal and drafting a plan…</b>
              <div className="skeleton w80" />
              <div className="skeleton w60" />
              <div className="skeleton w80" />
            </div>
          </div>
        )}
        {!isBusy && error && (
          <Callout tone="danger" role="alert">
            {error}
          </Callout>
        )}
        {!isBusy && run?.status === 'FAILED' && <FailedRun run={run} />}
        {!isBusy && run?.status === 'CLARIFYING' && (
          <form className="panel" onSubmit={handleAnswer}>
            <div className="panel-body">
              <span className="label">One question first</span>
              <b>{run.clarifying_question}</b>
              <label className="sr-only" htmlFor="answer">
                Your answer
              </label>
              <input
                id="answer"
                className="input"
                value={answer}
                maxLength={1000}
                autoFocus
                onChange={(event) => setAnswer(event.target.value)}
              />
              <div className="row" style={{ justifyContent: 'flex-end' }}>
                <button className="btn" type="button" onClick={reset}>
                  Cancel
                </button>
                <button className="btn btn-primary" type="submit" disabled={!answer.trim()}>
                  Answer and plan
                </button>
              </div>
            </div>
          </form>
        )}
        {!isBusy && run?.status === 'PLAN_READY' && (
          <PlanPreview
            run={run}
            canRun={!isAuditor}
            starting={starting}
            startError={startError}
            onRun={() => void handleRun(run)}
            onDiscard={reset}
          />
        )}
        {!isBusy && !run && !error && !isAuditor && (
          <div className="stack">
            <span className="label">Try</span>
            <div className="row">
              {EXAMPLES.map((example) => (
                <button key={example} className="chip" type="button" onClick={() => setGoal(example)}>
                  {example}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    </>
  )
}
