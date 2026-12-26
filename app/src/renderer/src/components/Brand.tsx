/**
 * The AgentOS brand, drawn from the approved sources in branding/ (mark.svg, mark-small.svg, lockup.svg,
 * signature-s.svg). Shapes and proportions are copied exactly; only the colours are tokens, so the mark follows the
 * light and dark themes: ink parts use currentColor, the dot uses --brand-coral, the keystone's separating stroke uses
 * --surface.
 */
import type { CSSProperties, ReactElement } from 'react'

/** At this size and below the small mark is used: thicker strokes and no keystone (branding/mark-small.svg). */
export const SMALL_MARK_MAX = 32
const LOCKUP_RATIO = 900 / 330

const DOT: CSSProperties = { fill: 'var(--brand-coral)' }
const KEYSTONE: CSSProperties = { stroke: 'var(--surface)' }
/** The traced brush S from branding/signature-s.svg. Never redrawn. */
const BRUSH_S =
  'M893,285 C925,255 978,215 978,188 C978,165 960,157 940,157 C800,165 575,310 440,425 C395,460 380,490 387,512 C395,532 425,536 455,533 C540,525 640,505 705,505 C680,570 560,610 420,670 C300,722 200,790 155,866 C210,800 320,752 450,700 C600,642 740,595 765,525 C772,505 760,486 735,482 C650,468 540,482 470,490 C455,492 452,480 470,462 C560,360 740,245 905,218 C930,213 935,232 893,285 Z'

/** branding/mark.svg: the Halo ring, the Keystone arch "A" with its crossbar and keystone, and the coral dot. */
function FullMarkShapes(): ReactElement {
  return (
    <>
      <path d="M14 92 A52 52 0 1 1 106 92" fill="none" stroke="currentColor" strokeWidth="3.5" strokeLinecap="round" />
      <path d="M36 102 V66 A24 24 0 0 1 84 66 V102" fill="none" stroke="currentColor" strokeWidth="12" />
      <path d="M36 84 H84" stroke="currentColor" strokeWidth="8" />
      <path d="M54 30 H66 L63.6 48 H56.4 Z" fill="currentColor" strokeWidth="3" style={KEYSTONE} />
      <circle cx="97" cy="27" r="8" style={DOT} />
    </>
  )
}

/** branding/mark-small.svg: the same mark for 32 px and below. */
function SmallMarkShapes(): ReactElement {
  return (
    <>
      <path d="M14 92 A52 52 0 1 1 106 92" fill="none" stroke="currentColor" strokeWidth="9" strokeLinecap="round" />
      <path d="M36 104 V66 A24 24 0 0 1 84 66 V104" fill="none" stroke="currentColor" strokeWidth="16" />
      <path d="M36 84 H84" stroke="currentColor" strokeWidth="12" />
      <circle cx="97" cy="25" r="13" style={DOT} />
    </>
  )
}

interface MarkProps {
  /** Width and height in CSS pixels. */
  size?: number
  /** Give a label only when the mark stands alone; next to the word "AgentOS" it is decorative and hidden. */
  label?: string
  className?: string
}

export function Mark({ size = 24, label, className }: MarkProps): ReactElement {
  const small = size <= SMALL_MARK_MAX
  const a11y = label ? { role: 'img', 'aria-label': label } : { 'aria-hidden': true as const }
  return (
    <svg
      viewBox="0 0 120 120"
      width={size}
      height={size}
      className={className}
      focusable="false"
      data-variant={small ? 'small' : 'full'}
      {...a11y}
    >
      {small ? <SmallMarkShapes /> : <FullMarkShapes />}
    </svg>
  )
}

interface LockupProps {
  /** Height in CSS pixels; the width follows the lockup's proportions (900 x 330). */
  height?: number
  className?: string
}

/** branding/lockup.svg: mark + "AgentO" in Bodoni Moda 500 + the brush S, composed exactly as approved. */
export function Lockup({ height = 56, className }: LockupProps): ReactElement {
  return (
    <svg
      viewBox="0 0 900 330"
      height={height}
      width={Math.round(height * LOCKUP_RATIO)}
      className={className}
      role="img"
      aria-label="AgentOS"
      focusable="false"
    >
      <g transform="translate(0,62) scale(1.55)" aria-hidden="true">
        <FullMarkShapes />
      </g>
      <text
        x="220"
        y="215"
        fontFamily="'Bodoni Moda', Didot, Georgia, serif"
        fontWeight="500"
        fontSize="124"
        fill="currentColor"
        aria-hidden="true"
      >
        AgentO
      </text>
      <g transform="translate(482,-30) scale(0.4)" fill="currentColor" aria-hidden="true">
        <path d={BRUSH_S} />
      </g>
    </svg>
  )
}
