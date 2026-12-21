import { reportDateLabel } from './reportDates'
import { useEffect, useRef, useState, type PointerEvent } from 'react'

type Sample = { x: number; y: number; date: string; amount: string; detail?: string }

// Both charts use a 600-unit viewBox, stretched to fit the available width.
export function useChartProbe(samples: Sample[], height: number) {
  const svg = useRef<SVGSVGElement>(null)
  const [selection, select] = useState<Sample>()
  const selected = selection && samples.find(s => s.date === selection.date && s.amount === selection.amount)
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
    readout: selected && <output className="chart-readout" data-low={selected.y < height / 2}>
      <span>{reportDateLabel(selected.date)}</span><strong>{selected.amount}</strong>
      {selected.detail && <small>{selected.detail}</small>}
    </output>,
  }
}
