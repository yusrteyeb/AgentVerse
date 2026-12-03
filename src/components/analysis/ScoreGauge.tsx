import { scoreTone } from '../../api/labels'

const RADIUS = 52
const CIRCUMFERENCE = 2 * Math.PI * RADIUS

interface ScoreGaugeProps {
  /** 0–100 */
  score: number
  size?: number
  label?: string
}

/** Circular 0–100 gauge, coloured with the verdict bands. */
export function ScoreGauge({ score, size = 148, label = 'Score global' }: ScoreGaugeProps) {
  const value = Math.max(0, Math.min(100, Math.round(score)))
  const offset = CIRCUMFERENCE * (1 - value / 100)
  return (
    <svg
      className={`gauge gauge--${scoreTone(value)}`}
      width={size}
      height={size}
      viewBox="0 0 128 128"
      role="img"
      aria-label={`${label} : ${value} sur 100`}
    >
      <circle className="gauge__track" cx="64" cy="64" r={RADIUS} />
      <circle
        className="gauge__value"
        cx="64"
        cy="64"
        r={RADIUS}
        strokeDasharray={CIRCUMFERENCE}
        strokeDashoffset={offset}
        transform="rotate(-90 64 64)"
      />
      <text className="gauge__number" x="64" y="66" textAnchor="middle" dominantBaseline="middle">
        {value}
      </text>
      <text className="gauge__unit" x="64" y="92" textAnchor="middle">
        / 100
      </text>
    </svg>
  )
}
