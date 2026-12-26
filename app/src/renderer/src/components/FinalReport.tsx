/** The final report of a run. It is built by the backend from recorded step results, never written by the AI model. */
import { useId } from 'react'
import type { FinalReport } from '../../../shared/api'
import { RunStatusPill, StepStatusPill } from './status'
import { Icon } from './ui'

export function FinalReportPanel({ report }: { report: FinalReport }) {
  const reasonOf = new Map(report.not_done.map((item) => [item.key, item.reason]))
  const actionKeys = new Set(report.actions.map((action) => action.key))
  const otherNotDone = report.not_done.filter((item) => !actionKeys.has(item.key))
  const titleId = useId()
  return (
    <section className="panel report" aria-labelledby={titleId}>
      <div className="panel-body">
        <div className="row">
          <span className="label">Final report</span>
          <RunStatusPill status={report.status} />
        </div>
        <h2 id={titleId} className="report-headline">
          {report.headline}
        </h2>
        {report.results.map((result) => (
          <div key={result.key} className="stack">
            <span className="small muted">
              <span className="mono">{result.key}</span> · {result.title}
            </span>
            <pre className="output result">{result.text}</pre>
          </div>
        ))}
        {report.actions.length > 0 && (
          <div className="stack">
            <span className="label">Actions</span>
            <ul className="report-list">
              {report.actions.map((action) => (
                <li key={action.key}>
                  <div className="row">
                    <StepStatusPill status={action.status} />
                    <b>{action.title}</b>
                    <span className="mono muted">{action.tool}</span>
                  </div>
                  {action.verification && (
                    <span className="small verified">
                      <Icon name="check" />
                      Checked: {action.verification}
                    </span>
                  )}
                  {reasonOf.get(action.key) && <span className="small muted">{reasonOf.get(action.key)}</span>}
                </li>
              ))}
            </ul>
          </div>
        )}
        {otherNotDone.length > 0 && (
          <div className="stack">
            <span className="label">Not done</span>
            <ul className="report-list">
              {otherNotDone.map((item) => (
                <li key={item.key}>
                  <div className="row">
                    <StepStatusPill status={item.status} />
                    <b>{item.title}</b>
                  </div>
                  {item.reason && <span className="small muted">{item.reason}</span>}
                </li>
              ))}
            </ul>
          </div>
        )}
        <p className="small muted" style={{ margin: 0 }}>
          This report lists only what the steps recorded. Nothing in it was written by the AI model.
        </p>
      </div>
    </section>
  )
}
