/**
 * What the overlay captured when it was summoned (the active window, highlighted text, the clipboard), shown before
 * anything is sent. Each chip previews one short line; the person removes any chip they do not want to send.
 */
import type { ContextChip, ContextChipKind } from '../../../shared/api'
import { Icon } from './ui'

const PREVIEW_CHARS = 60
/** What the backend keeps of a chip and the planner sees (CHIP_EXCERPT_CHARS): hovering shows all of it. */
const FULL_CHARS = 500
const LABELS: Record<ContextChipKind, string> = {
  window: 'Window',
  selection: 'Selection',
  clipboard: 'Clipboard',
  file: 'File'
}

export function chipPreview(text: string): string {
  const line = text.replace(/\s+/g, ' ').trim()
  return line.length > PREVIEW_CHARS ? `${line.slice(0, PREVIEW_CHARS - 1)}…` : line
}

interface ContextChipsProps {
  chips: ContextChip[]
  onRemove: (index: number) => void
}

export function ContextChips({ chips, onRemove }: ContextChipsProps) {
  return (
    <ul className="context-chips" aria-label="Context sent with your goal">
      {chips.map((chip, index) => (
        <li key={`${chip.kind}-${index}`} className="context-chip">
          <span className="context-chip-kind">{LABELS[chip.kind]}</span>
          <span className="context-chip-text" title={chip.text.slice(0, FULL_CHARS)}>
            {chipPreview(chip.text)}
          </span>
          <button
            type="button"
            className="context-chip-remove"
            aria-label={`Don't send the ${LABELS[chip.kind].toLowerCase()}`}
            onClick={() => onRemove(index)}
          >
            <Icon name="x" />
          </button>
        </li>
      ))}
    </ul>
  )
}
