/** Focus rules for Home: new things that need the person (a question, an approval) may take focus, but never from
 * someone mid-sentence. */
export const COMPOSER_ID = 'home-goal'

/**
 * True while the person is writing somewhere. Any focused field counts (a reject reason, an edited payload, an answer),
 * except the composer while it is empty: that is where focus rests right after sending.
 */
export function isTyping(): boolean {
  const active = document.activeElement
  if (!(active instanceof HTMLElement)) return false
  if (active.id === COMPOSER_ID) return active instanceof HTMLTextAreaElement && active.value.length > 0
  return (
    active.isContentEditable ||
    active instanceof HTMLInputElement ||
    active instanceof HTMLTextAreaElement ||
    active instanceof HTMLSelectElement
  )
}

/** Focus is nowhere useful: on the page itself, typically because the focused control was just removed. */
export function focusIsLost(): boolean {
  const active = document.activeElement
  return !active || active === document.body
}

export function focusComposer(): void {
  document.getElementById(COMPOSER_ID)?.focus()
}
