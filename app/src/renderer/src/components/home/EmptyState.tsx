/**
 * A new conversation: a greeting by name and time of day, and a few one-tap starts. Suggestions are goals this profile
 * has asked for before (from the recommendations API); with none yet, three example goals. A tap only fills the
 * composer; nothing is planned or run until the person sends it.
 */
import type { Recommendation } from '../../../../shared/api'
import { EXAMPLE_GOALS } from '../../lib/examples'
import { Icon } from '../ui'
import { firstName, partOfDay } from './model'

const MAX_SUGGESTIONS = 4

interface EmptyStateProps {
  displayName: string
  /** null while recommendations load. */
  recommendations: Recommendation[] | null
  canSubmit: boolean
  onPick: (goal: string) => void
  now?: Date
}

function timesAsked(runs: number): string {
  return runs === 1 ? 'Asked once before' : `Asked ${runs} times before`
}

export function EmptyState({ displayName, recommendations, canSubmit, onPick, now = new Date() }: EmptyStateProps) {
  const name = firstName(displayName)
  const personal = (recommendations ?? []).slice(0, MAX_SUGGESTIONS)
  const showExamples = recommendations !== null && personal.length === 0

  return (
    <div className="home-empty">
      <h1 className="home-greeting">
        {partOfDay(now.getHours())}
        {name && (
          <>
            , <em>{name}</em>
          </>
        )}
      </h1>
      <p className="home-lede">
        {canSubmit
          ? 'Tell AgentOS what you need. You see the plan before anything runs, and you approve anything it sends.'
          : 'Your profile is read-only: you can open earlier conversations, but not start new work.'}
      </p>
      {canSubmit && personal.length > 0 && (
        <section className="home-suggestions" aria-labelledby="home-suggest-title">
          <h2 id="home-suggest-title" className="label home-suggest-title">
            <span className="home-ready-dot" aria-hidden="true" />
            Suggested for you
          </h2>
          <ul>
            {personal.map((rec) => (
              <li key={rec.goal_key}>
                <button className="home-suggestion" type="button" onClick={() => onPick(rec.goal_text)}>
                  <span className="home-suggestion-text">{rec.goal_text}</span>
                  <span className="small muted">{timesAsked(rec.runs)}</span>
                  <Icon name="arrow" />
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
      {canSubmit && showExamples && (
        <section className="home-suggestions" aria-labelledby="home-try-title">
          <h2 id="home-try-title" className="label home-suggest-title">
            Try one of these
          </h2>
          <ul>
            {EXAMPLE_GOALS.map((goal) => (
              <li key={goal}>
                <button className="home-suggestion" type="button" onClick={() => onPick(goal)}>
                  <span className="home-suggestion-text">{goal}</span>
                  <Icon name="arrow" />
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}
