/** The Home composer: an auto-growing text box docked under the conversation. Enter sends, Shift+Enter adds a line. */
import { useLayoutEffect, type FormEvent, type KeyboardEvent, type RefObject } from 'react'
import { Icon } from '../ui'
import { COMPOSER_ID } from './focus'
import { GOAL_LIMIT } from './model'

/** The character count appears once a goal gets this close to the limit. */
const COUNT_FROM = GOAL_LIMIT - 400
const MAX_HEIGHT_PX = 240

interface ComposerProps {
  value: string
  onChange: (value: string) => void
  onSend: (text: string) => void
  sending: boolean
  /** Set for a read-only profile: the box is disabled and this says why. */
  disabledReason: string | null
  inputRef: RefObject<HTMLTextAreaElement | null>
}

export function Composer({ value, onChange, onSend, sending, disabledReason, inputRef }: ComposerProps) {
  const disabled = disabledReason !== null
  const canSend = !disabled && !sending && value.trim().length > 0
  const left = GOAL_LIMIT - value.length

  // Grow with the text, up to a cap; beyond it the box scrolls.
  useLayoutEffect(() => {
    const box = inputRef.current
    if (!box) return
    box.style.height = 'auto'
    box.style.height = `${Math.min(box.scrollHeight, MAX_HEIGHT_PX)}px`
  }, [value, inputRef])

  function submit(): void {
    if (canSend) onSend(value.trim())
  }

  function handleSubmit(event: FormEvent): void {
    event.preventDefault()
    submit()
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>): void {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      submit()
    }
  }

  return (
    <form className="home-composer" onSubmit={handleSubmit} aria-label="Ask AgentOS">
      <div className={`home-composer-box${disabled ? ' is-disabled' : ''}`}>
        <label className="sr-only" htmlFor={COMPOSER_ID}>
          Message AgentOS
        </label>
        <textarea
          id={COMPOSER_ID}
          ref={inputRef}
          rows={1}
          maxLength={GOAL_LIMIT}
          value={value}
          disabled={disabled}
          aria-describedby="home-composer-hint"
          placeholder={disabled ? 'Read-only profile' : 'Ask AgentOS to take care of something…'}
          onChange={(event) => onChange(event.target.value)}
          onKeyDown={handleKeyDown}
        />
        <button className="home-send" type="submit" disabled={!canSend} aria-label="Send">
          <Icon name="send" />
        </button>
      </div>
      <p id="home-composer-hint" className="home-composer-hint small muted">
        {disabledReason ?? (
          <>
            <span className="kbd">Enter</span> send · <span className="kbd">Shift+Enter</span> new line · Nothing runs
            until you press Run
          </>
        )}
        {!disabled && value.length >= COUNT_FROM && (
          <span className={`num home-count${left < 100 ? ' is-low' : ''}`}>{left} characters left</span>
        )}
      </p>
    </form>
  )
}
