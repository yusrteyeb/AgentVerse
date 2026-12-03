import type { CSSProperties } from 'react'

interface SpinnerProps {
  /** Accessible text (also shown when `showLabel`). */
  label?: string
  showLabel?: boolean
  /** Diameter in px. */
  size?: number
  /** Centred block with vertical padding (page loading). */
  block?: boolean
}

export function Spinner({ label = 'Chargement…', showLabel = false, size = 20, block = false }: SpinnerProps) {
  return (
    <span
      className={`spinner${block ? ' spinner--block' : ''}`}
      role="status"
      aria-live="polite"
      style={{ '--spinner-size': `${size}px` } as CSSProperties}
    >
      <span className="spinner__circle" aria-hidden="true" />
      {showLabel ? <span>{label}</span> : <span className="visually-hidden">{label}</span>}
    </span>
  )
}
