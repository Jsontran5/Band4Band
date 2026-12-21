import { reportDateLabel } from './reportDates'
import { useEffect, useLayoutEffect, useRef, useState, type PointerEvent } from 'react'

type Sample = { x: number; y: number; date: string; amount: string; detail?: string }

// Both charts use a 600-unit viewBox, stretched to fit the available width.
export function useChartProbe(samples: Sample[], height: number) {
  const svg = useRef<SVGSVGElement>(null)
  const [selection, select] = useState<Sample>()
  const selected = selection && samples.find(s => s.date === selection.date && s.amount === selection.amount)
  const readout = useRef<HTMLOutputElement>(null)
  const x = selected?.x
  const y = selected?.y
  useLayoutEffect(() => {
    const chart = svg.current
    const bubble = readout.current
    const plot = chart?.parentElement
    if (!chart || !bubble || !plot || x === undefined || y === undefined) return

    const position = () => {
      // The plot includes a variable-width currency axis. Map the SVG point
      // into the plot before clamping the bubble to its outer edges.
      const bounds = plot.getBoundingClientRect()
      const drawing = chart.getBoundingClientRect()
      const size = bubble.getBoundingClientRect()
      const cx = drawing.left - bounds.left + drawing.width * x / 600
      const cy = drawing.top - bounds.top + drawing.height * y / height
      const left = Math.max(0, Math.min(cx - size.width / 2, bounds.width - size.width))
      const below = cy < size.height + 15 && cy < bounds.height / 2
      bubble.style.left = left + 'px'
      bubble.style.top = (below ? cy + 15 : cy - 15 - size.height) + 'px'
      const tip = cx - left
      bubble.style.setProperty('--tip', tip + 'px')
      bubble.style.setProperty('--corner', Math.max(0, Math.min(12, size.width - tip - 6)) + 'px')
      bubble.dataset.below = String(below)
    }
    position()
    const observer = new ResizeObserver(position)
    for (const element of [chart, plot, bubble]) observer.observe(element)
    return () => observer.disconnect()
  }, [x, y, height])

  const active = !!selected
  useEffect(() => {
    if (!active) return
    function outside(event: globalThis.PointerEvent) {
      if (!svg.current?.contains(event.target as Node)) select(undefined)
    }
    function escape(event: KeyboardEvent) {
      if (event.key === 'Escape') select(undefined)
    }
    document.addEventListener('pointerdown', outside, true)
    document.addEventListener('keydown', escape)
    return () => {
      document.removeEventListener('pointerdown', outside, true)
      document.removeEventListener('keydown', escape)
    }
  }, [active])

  function inspect(event: PointerEvent<SVGSVGElement>) {
    if (!samples.length || !event.isPrimary) return
    const bounds = event.currentTarget.getBoundingClientRect()
    const x = (event.clientX - bounds.left) * 600 / bounds.width
    const nearest = samples.reduce((best, s) => Math.abs(s.x - x) < Math.abs(best.x - x) ? s : best)
    select(nearest)
  }

  return {
    handlers: {
      ref: svg,
      onPointerUp: inspect,
      onPointerMove(event: PointerEvent<SVGSVGElement>) {
        if (event.buttons === 1) inspect(event)
      },
    },
    point(date: string) {
      const show = () => select(samples.find(s => s.date === date))
      return {
        role: 'button', tabIndex: 0, 'aria-pressed': selected?.date === date,
        onFocus(event: React.FocusEvent<SVGCircleElement>) {
          if (event.currentTarget.matches(':focus-visible')) show()
        },
        onKeyDown(event: React.KeyboardEvent) {
          if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); show() }
        },
        onClick(event: React.MouseEvent) { if (event.detail === 0) show() },
      }
    },
    marker: selected && <g pointerEvents="none" aria-hidden="true">
      <line x1={selected.x} x2={selected.x} y1="0" y2={height} stroke="currentColor" strokeDasharray="4 4" opacity=".7" />
      <line x1={selected.x} x2={selected.x} y1={selected.y} y2={selected.y + 0.01}
        stroke="currentColor" strokeLinecap="round" strokeWidth="10" vectorEffect="non-scaling-stroke" />
    </g>,
    readout: selected && <output ref={readout} className="chart-readout">
      <span>{reportDateLabel(selected.date)}</span><strong>{selected.amount}</strong>
      {selected.detail && <small>{selected.detail}</small>}
    </output>,
  }
}
