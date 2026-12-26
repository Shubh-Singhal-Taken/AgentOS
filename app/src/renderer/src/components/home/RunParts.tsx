/** The parts of a run shown inside a Home conversation: a clarifying question, live progress, and the outcome. */
import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import type { Run } from '../../../../shared/api'
import { FailedRun } from '../FailedRun'
import { FinalReportPanel } from '../FinalReport'
import { RunFeedback } from '../RunFeedback'
import { RunStatusPill, StepStatusPill } from '../status'
import { AgentChip, Callout, Icon } from '../ui'
import { isTyping } from './focus'

const ANSWER_LIMIT = 1000

interface ClarifyFormProps {
  question: string
  busy: boolean
  onAnswer: (answer: string) => void
}

/** One question before planning, answered inline. */
export function ClarifyForm({ question, busy, onAnswer }: ClarifyFormProps) {
  const [answer, setAnswer] = useState('')
  const fieldId = useId()
  const field = useRef<HTMLInputElement>(null)

  // The question needs an answer, so it takes focus, unless the person is already writing (the next message, say).
  useEffect(() => {
    if (!isTyping()) field.current?.focus()
  }, [])

  function handleSubmit(event: FormEvent): void {
    event.preventDefault()
    if (!answer.trim() || busy) return
    onAnswer(answer.trim())
  }

  return (
    <form className="home-clarify" onSubmit={handleSubmit}>
      <span className="label">One question first</span>
      <label htmlFor={fieldId} className="home-clarify-question">
        {question}
      </label>
      <div className="row">
        <input
          id={fieldId}
          ref={field}
          className="input"
          value={answer}
          maxLength={ANSWER_LIMIT}
          disabled={busy}
          onChange={(event) => setAnswer(event.target.value)}
        />
        <button className="btn btn-primary" type="submit" disabled={busy || !answer.trim()}>
          Answer
        </button>
      </div>
    </form>
  )
}

/** Each step's title, agent and status while the run is in progress. */
export function RunProgress({ run }: { run: Run }) {
  const steps = run.steps.filter((step) => !step.superseded_by)
  const done = steps.filter((step) => step.status === 'succeeded').length
  return (
    <section className="home-progress" aria-label="Run progress">
      <div className="row">
        <RunStatusPill status={run.status} />
        <span className="small muted num">
          {done} of {steps.length} steps done
        </span>
        <a className="small home-progress-link" href={`#workspace/${run.run_id}`}>
          Follow in Execution Workspace
        </a>
      </div>
      <ol className="home-steps">
        {steps.map((step) => (
          <li key={step.key} className="home-step">
            <span className="home-step-title">{step.title}</span>
            <AgentChip agent={step.agent} />
            <StepStatusPill status={step.status} />
          </li>
        ))}
      </ol>
    </section>
  )
}

interface RunOutcomeProps {
  run: Run
  profileId: string
  canRate: boolean
}

/** A finished run: why planning failed, or the backend's final report, then the "Was this helpful?" rating. */
export function RunOutcome({ run, profileId, canRate }: RunOutcomeProps) {
  const neverStarted = run.started_at === null
  if (run.status === 'FAILED' && neverStarted) return <FailedRun run={run} />
  if (run.status === 'CANCELLED' && neverStarted) {
    return <Callout tone="info">This plan was cancelled before it ran. Nothing was sent.</Callout>
  }
  return (
    <div className="home-outcome">
      {run.final_report ? (
        <FinalReportPanel report={run.final_report} />
      ) : (
        <div className="row">
          <RunStatusPill status={run.status} />
          {run.summary && <p className="home-outcome-summary">{run.summary}</p>}
        </div>
      )}
      <a className="small home-progress-link" href={`#workspace/${run.run_id}`}>
        <Icon name="runs" />
        Every step of this run
      </a>
      {canRate && <RunFeedback key={run.run_id} profileId={profileId} runId={run.run_id} />}
    </div>
  )
}
