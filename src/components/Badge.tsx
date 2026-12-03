import type { ReactNode } from 'react'
import {
  SEVERITY_LABELS,
  SEVERITY_TONES,
  STATUS_LABELS,
  STATUS_TONES,
  VERDICT_LABELS,
  VERDICT_TONES,
  type Tone,
} from '../api/labels'
import type { ProjectStatus, Severity, Verdict } from '../api/types'

type BadgeProps =
  | { kind: 'status'; value: ProjectStatus }
  | { kind: 'verdict'; value: Verdict }
  | { kind: 'severity'; value: Severity }
  | { kind?: undefined; tone?: Tone; children: ReactNode }

function resolve(props: BadgeProps): { tone: Tone; label: ReactNode } {
  switch (props.kind) {
    case 'status':
      return { tone: STATUS_TONES[props.value], label: STATUS_LABELS[props.value] }
    case 'verdict':
      return { tone: VERDICT_TONES[props.value], label: VERDICT_LABELS[props.value] }
    case 'severity':
      return { tone: SEVERITY_TONES[props.value], label: SEVERITY_LABELS[props.value] }
    default:
      return { tone: props.tone ?? 'neutral', label: props.children }
  }
}

/** Pill label: `<Badge kind="status" value="DONE" />`, `kind="verdict"`, `kind="severity"`, or a free `tone`. */
export function Badge(props: BadgeProps) {
  const { tone, label } = resolve(props)
  return <span className={`badge badge--${tone}`}>{label}</span>
}
