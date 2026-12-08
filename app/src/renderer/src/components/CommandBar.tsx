/**
 * Global command bar: Ctrl+K (Cmd+K) from any screen. It jumps to a screen, or plans a goal exactly as the Command
 * Center does (the same planner, through api.submitGoal). A finished plan opens in the Execution Workspace, where it is
 * reviewed and started: nothing runs from here. While the bar is open it is a modal dialog and the shell keeps the rest
 * of the page inert.
 */
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent as ReactKeyboardEvent, type RefObject } from 'react'
import type { ApiResult, LlmStatus, Profile, Run } from '../../../shared/api'
import type { NavItem, RouteId } from './Shell'
import { FailedRun } from './FailedRun'
import { Callout, Icon } from './ui'
import { api, describeError, errorMessage } from '../lib/api'

const GOAL_LIMIT = 2000
const AUDITOR_NOTE =
  'Auditors can review runs and the audit log, but cannot submit goals. Ask an Admin or a Member to plan this goal.'
const TAB_TARGETS =
  'button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])'

/** Why the last attempt did not produce a plan: the backend or model answered with an error, or returned a failed run. */
type Failure = { message: string } | { run: Run }

interface CommandBarProps {
  open: boolean
  onClose: () => void
  /** Where the bar can go, in the order the rail lists them. */
  screens: ReadonlyArray<NavItem>
  onNavigate: (route: RouteId, param?: string) => void
  profile: Profile
  llm: LlmStatus | null
  /** The control that had keyboard focus when the bar was opened. */
  openedFrom: RefObject<HTMLElement | null>
  /** Receives focus on close when that control is no longer on screen. */
  fallbackFocus: RefObject<HTMLElement | null>
}

export function CommandBar({
  open,
  onClose,
  screens,
  onNavigate,
  profile,
  llm,
  openedFrom,
  fallbackFocus
}: CommandBarProps) {
  const canSubmit = profile.role !== 'auditor'
  const [query, setQuery] = useState('')
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<Failure | null>(null)
  const [question, setQuestion] = useState<Run | null>(null)
  const [answer, setAnswer] = useState('')
  const [active, setActive] = useState(-1)
  const dialogRef = useRef<HTMLDivElement>(null)
  const goalRef = useRef<HTMLTextAreaElement>(null)
  const answerRef = useRef<HTMLInputElement>(null)
  const listRef = useRef<HTMLUListElement>(null)
  const modelReady = !llm || llm.configured

  // Escape closes the bar from anywhere in it, including while typing in its field.
  useEffect(() => {
    if (!open) return
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key === 'Escape' && !event.isComposing) {
        event.preventDefault()
        onClose()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [open, onClose])

  // Opening moves focus into the bar. Closing (the cleanup) hands it back to the control the person came from, or to
  // the screen behind the bar when that control has since been removed.
  useEffect(() => {
    if (!open) return
    const field = goalRef.current
    if (field) {
      field.focus()
      field.setSelectionRange(field.value.length, field.value.length)
    }
    return () => {
      const target = openedFrom.current
      const destination = target?.isConnected ? target : fallbackFocus.current
      destination?.focus()
    }
  }, [open, openedFrom, fallbackFocus])

  // A question from the Supervisor takes focus, as it does in the Command Center.
  useEffect(() => {
    if (open && question) answerRef.current?.focus()
  }, [open, question])

  /** The goal field (or the answer field) and the screen rows, in the order the arrow keys move through them. */
  function arrowStops(): HTMLElement[] {
    const field = question ? answerRef.current : goalRef.current
    const rows = listRef.current ? Array.from(listRef.current.querySelectorAll<HTMLButtonElement>('button')) : []
    return field ? [field, ...rows] : rows
  }

  function handleKeyDown(event: ReactKeyboardEvent<HTMLDivElement>): void {
    if (event.key === 'Tab') {
      // Keep Tab inside the dialog: the page behind it is inert and cannot take focus.
      const targets = dialogRef.current ? Array.from(dialogRef.current.querySelectorAll<HTMLElement>(TAB_TARGETS)) : []
      const index = targets.indexOf(document.activeElement as HTMLElement)
      const leaving = event.shiftKey ? index <= 0 : index === -1 || index === targets.length - 1
      if (!leaving) return
      event.preventDefault()
      targets[event.shiftKey ? targets.length - 1 : 0]?.focus()
      return
    }
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
    const field = question ? answerRef.current : goalRef.current
    // In the multi-line goal field the arrows keep moving the caret while there is another line to go to.
    if (field && document.activeElement === field) {
      const caretEnd = field.selectionEnd ?? field.value.length
      const caretStart = field.selectionStart ?? 0
      const rest = event.key === 'ArrowDown' ? field.value.slice(caretEnd) : field.value.slice(0, caretStart)
      if (rest.includes('\n')) return
    }
    const stops = arrowStops()
    if (stops.length < 2) return
    event.preventDefault()
    const index = stops.indexOf(document.activeElement as HTMLElement)
    const step = event.key === 'ArrowDown' ? 1 : -1
    stops[index === -1 ? (step === 1 ? 0 : stops.length - 1) : (index + step + stops.length) % stops.length]?.focus()
  }

  function handleGoalKeyDown(event: ReactKeyboardEvent<HTMLTextAreaElement>): void {
    // Enter plans the goal (Shift+Enter starts a new line). Enter that confirms an IME candidate is only typing.
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      void planGoal()
    }
  }

  async function plan(request: Promise<ApiResult<Run>>): Promise<void> {
    setBusy(true)
    setFailure(null)
    try {
      const result = await request
      const run = result.ok ? result.data : undefined
      if (run?.status === 'CLARIFYING') {
        // The Execution Workspace cannot take an answer, so the Supervisor's question is answered here.
        setQuestion(run)
        setAnswer('')
      } else {
        setQuestion(null)
        if (!run) setFailure({ message: errorMessage(result, 'The plan could not be created.') })
        else if (run.status === 'FAILED') setFailure({ run })
        else {
          setQuery('')
          onNavigate('workspace', run.run_id)
        }
      }
    } catch (error: unknown) {
      setFailure({ message: describeError(error) })
    } finally {
      setBusy(false)
    }
  }

  async function planGoal(): Promise<void> {
    if (!canSubmit || busy || !modelReady || !query.trim()) return
    await plan(api.submitGoal(profile.profile_id, query))
  }

  async function answerQuestion(): Promise<void> {
    if (!question || busy || !answer.trim()) return
    await plan(api.answerClarification(profile.profile_id, question.run_id, answer))
  }

  function handlePlan(event: FormEvent): void {
    event.preventDefault()
    void planGoal()
  }

  function handleAnswer(event: FormEvent): void {
    event.preventDefault()
    void answerQuestion()
  }

  if (!open) return null

  const needle = query.trim().toLowerCase()
  const matches = needle ? screens.filter((screen) => screen.label.toLowerCase().includes(needle)) : screens
  const tabbedRow = active >= 0 ? active : 0

  return (
    <div className="command-bar-layer">
      <div className="command-bar-backdrop" onClick={onClose} aria-hidden="true" />
      <div
        className="command-bar"
        role="dialog"
        aria-modal="true"
        aria-labelledby="command-bar-title"
        aria-describedby="command-bar-hint"
        aria-busy={busy}
        ref={dialogRef}
        onKeyDown={handleKeyDown}
      >
        <h2 id="command-bar-title" className="sr-only">
          Command bar
        </h2>
        <form className="command-bar-field" onSubmit={handlePlan}>
          <Icon name="command" />
          <label className="sr-only" htmlFor="command-bar-goal">
            {canSubmit ? 'Goal, or part of a screen name' : 'Part of a screen name'}
          </label>
          <textarea
            id="command-bar-goal"
            ref={goalRef}
            rows={1}
            maxLength={GOAL_LIMIT}
            value={query}
            disabled={busy}
            placeholder={canSubmit ? 'Type a goal, or search for a screen…' : 'Search for a screen…'}
            onChange={(event) => {
              setQuery(event.target.value)
              setActive(-1)
            }}
            onFocus={() => setActive(-1)}
            onKeyDown={handleGoalKeyDown}
          />
          {canSubmit && (
            <button className="btn btn-primary" type="submit" disabled={busy || !modelReady || !query.trim()}>
              {busy ? 'Planning…' : 'Plan goal'}{' '}
              <span className="kbd" aria-hidden="true">
                Enter
              </span>
            </button>
          )}
          <button className="btn" type="button" onClick={onClose}>
            Close{' '}
            <span className="kbd" aria-hidden="true">
              Esc
            </span>
          </button>
        </form>

        <div className="command-bar-body">
          {busy && (
            <p className="command-bar-status" role="status">
              The Supervisor is reading your goal and drafting a plan…
            </p>
          )}
          {!busy && question && (
            <form className="stack" onSubmit={handleAnswer}>
              <span className="label">One question first</span>
              <b>{question.clarifying_question}</b>
              <label className="sr-only" htmlFor="command-bar-answer">
                Your answer
              </label>
              <input
                id="command-bar-answer"
                ref={answerRef}
                className="input"
                value={answer}
                maxLength={1000}
                placeholder="Your answer"
                onChange={(event) => setAnswer(event.target.value)}
              />
              <p className="small muted" style={{ margin: 0 }}>
                Answering continues planning. The plan then opens in the Execution Workspace; nothing runs until you
                start it there.
              </p>
              <div className="row" style={{ justifyContent: 'flex-end' }}>
                <button className="btn" type="button" onClick={() => setQuestion(null)}>
                  Back to my goal
                </button>
                <button className="btn btn-primary" type="submit" disabled={!answer.trim()}>
                  Answer and plan
                </button>
              </div>
            </form>
          )}
          {!busy && !question && failure && (
            <div className="stack">
              {'run' in failure ? <FailedRun run={failure.run} /> : <Callout tone="danger" role="alert">{failure.message}</Callout>}
            </div>
          )}
          {!busy && !question && !failure && (
            <>
              {!canSubmit && <p className="small muted command-bar-note">{AUDITOR_NOTE}</p>}
              {canSubmit && llm?.drive_notice && <p className="small command-bar-note">{llm.drive_notice}</p>}
              {canSubmit && llm && !llm.configured && (
                <p className="small command-bar-note" role="status">
                  <b>The AI model is not ready.</b> {llm.problem ?? `${llm.label} is selected but ${llm.key_name} is not set.`}{' '}
                  Planning will not work until then.{' '}
                  <a
                    href="#settings"
                    onClick={(event) => {
                      event.preventDefault()
                      onNavigate('settings')
                    }}
                  >
                    Open Settings
                  </a>
                </p>
              )}
              {canSubmit && llm?.privacy_note && <p className="small muted command-bar-note">{llm.privacy_note}</p>}
              {canSubmit && query.trim() && (
                <p className="small muted command-bar-note">
                  Enter plans this goal. The plan opens in the Execution Workspace; nothing runs until you start it there.
                </p>
              )}
              <ul className="command-bar-list" aria-label="Go to screen" ref={listRef}>
                {matches.map((screen, index) => (
                  <li key={screen.id}>
                    <button
                      className={`command-bar-item${index === active ? ' is-active' : ''}`}
                      type="button"
                      tabIndex={index === tabbedRow ? 0 : -1}
                      onFocus={() => setActive(index)}
                      onClick={() => onNavigate(screen.id)}
                    >
                      <Icon name={screen.icon} />
                      <span>{screen.label}</span>
                      <span className="kbd" aria-hidden="true">
                        Enter
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
              {matches.length === 0 && (
                <p className="small muted command-bar-note">
                  No screen matches “{query.trim()}”. {canSubmit ? 'Enter plans it as a goal.' : ''}
                </p>
              )}
            </>
          )}
        </div>
        <p id="command-bar-hint" className="command-bar-hint small muted">
          <span className="kbd">↑</span> <span className="kbd">↓</span> choose · <span className="kbd">Enter</span> open ·{' '}
          <span className="kbd">Esc</span> close
        </p>
      </div>
    </div>
  )
}
