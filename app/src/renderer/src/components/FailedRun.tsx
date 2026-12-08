/** A run whose planning failed: the AI model could not be reached, or its plan was rejected. Nothing was run. */
import type { Run } from '../../../shared/api'
import { Callout } from './ui'

export function FailedRun({ run }: { run: Run }) {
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
