/** The brand components draw the approved shapes, follow the theme tokens, and are labelled for assistive tech. */
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { Lockup, Mark } from './Brand'

function svgOf(container: HTMLElement): SVGSVGElement {
  const svg = container.querySelector('svg')
  if (!svg) throw new Error('no svg rendered')
  return svg
}

describe('Mark', () => {
  it('uses the small geometry (no keystone, thicker ring) at 32 px and below', () => {
    const { container } = render(<Mark size={32} />)
    const svg = svgOf(container)
    expect(svg.dataset.variant).toBe('small')
    expect(svg.querySelectorAll('path')).toHaveLength(3)
    expect(svg.querySelector('path')?.getAttribute('stroke-width')).toBe('9')
    expect(svg.querySelector('circle')?.getAttribute('r')).toBe('13')
  })

  it('uses the full mark with the keystone above 32 px', () => {
    const { container } = render(<Mark size={48} />)
    const svg = svgOf(container)
    expect(svg.dataset.variant).toBe('full')
    expect(svg.querySelectorAll('path')).toHaveLength(4)
    expect(container.querySelector('path[d="M54 30 H66 L63.6 48 H56.4 Z"]')).toBeTruthy()
    expect(svg.getAttribute('width')).toBe('48')
  })

  it('draws ink in currentColor, the dot in brand coral and the keystone stroke in the surface colour', () => {
    const { container } = render(<Mark size={64} />)
    const ring = container.querySelector('path[d="M14 92 A52 52 0 1 1 106 92"]')
    const keystone = container.querySelector('path[d="M54 30 H66 L63.6 48 H56.4 Z"]') as SVGPathElement | null
    const dot = container.querySelector('circle') as SVGCircleElement | null
    expect(ring?.getAttribute('stroke')).toBe('currentColor')
    expect(keystone?.style.stroke).toBe('var(--surface)')
    expect(dot?.style.fill).toBe('var(--brand-coral)')
  })

  it('is hidden from assistive tech when decorative, and a labelled image when given a label', () => {
    const { container, rerender } = render(<Mark />)
    expect(svgOf(container).getAttribute('aria-hidden')).toBe('true')
    expect(screen.queryByRole('img')).toBeNull()
    rerender(<Mark label="AgentOS" />)
    expect(screen.getByRole('img', { name: 'AgentOS' })).toBeTruthy()
  })
})

describe('Lockup', () => {
  it('is one labelled image: the mark, "AgentO" in Bodoni Moda 500 and the brush S', () => {
    const { container } = render(<Lockup height={66} />)
    const lockup = screen.getByRole('img', { name: 'AgentOS' })
    expect(lockup.getAttribute('viewBox')).toBe('0 0 900 330')
    expect(lockup.getAttribute('width')).toBe('180')
    const word = container.querySelector('text')
    expect(word?.textContent).toBe('AgentO')
    expect(word?.getAttribute('font-family')).toContain('Bodoni Moda')
    expect(word?.getAttribute('font-weight')).toBe('500')
    expect(container.querySelector('path[d^="M893,285"]')).toBeTruthy()
    expect(container.querySelector('g[transform="translate(482,-30) scale(0.4)"]')).toBeTruthy()
  })
})
