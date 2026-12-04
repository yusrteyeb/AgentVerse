// Client-side validation mirroring docs/ARCHITECTURE.md §4 (same rules as the server).
import type { Project, ProjectCreate } from '../../api/types'

export const CURRENCIES = ['TND', 'EUR', 'USD'] as const

export const LIMITS = {
  title: { min: 3, max: 120 },
  description: { min: 20, max: 5000 },
  sector: { min: 2, max: 60 },
  target_market: { min: 2, max: 200 },
  horizon_months: { min: 1, max: 120 },
  assumptions: { max: 3000 },
} as const

/** Raw form state: every input is a string. */
export interface ProjectFormValues {
  title: string
  description: string
  sector: string
  target_market: string
  budget: string
  currency: string
  horizon_months: string
  assumptions: string
}

export type ProjectFormField = keyof ProjectFormValues
export type ProjectFormErrors = Partial<Record<ProjectFormField, string>>

export const FIELD_ORDER: ProjectFormField[] = [
  'title',
  'description',
  'sector',
  'target_market',
  'budget',
  'currency',
  'horizon_months',
  'assumptions',
]

export const EMPTY_VALUES: ProjectFormValues = {
  title: '',
  description: '',
  sector: '',
  target_market: '',
  budget: '',
  currency: 'TND',
  horizon_months: '12',
  assumptions: '',
}

export function valuesFromProject(project: Project): ProjectFormValues {
  return {
    title: project.title,
    description: project.description,
    sector: project.sector,
    target_market: project.target_market,
    budget: String(project.budget),
    currency: project.currency,
    horizon_months: String(project.horizon_months),
    assumptions: project.assumptions ?? '',
  }
}

/** Count characters the way the server does (code points, after trimming). */
export function charCount(text: string): number {
  return [...text.trim()].length
}

function lengthError(value: string, min: number | undefined, max: number, required: boolean): string | undefined {
  const length = charCount(value)
  if (length === 0) return required ? 'Ce champ est obligatoire.' : undefined
  if (min !== undefined && length < min) return `Au moins ${min} caractères (actuellement ${length}).`
  if (length > max) return `Au plus ${max} caractères (actuellement ${length}).`
  return undefined
}

function parseNumber(text: string): number | null {
  const normalised = text.trim().replace(/\s/g, '').replace(',', '.')
  if (normalised === '') return null
  const value = Number(normalised)
  return Number.isFinite(value) ? value : Number.NaN
}

export function validateField(field: ProjectFormField, values: ProjectFormValues): string | undefined {
  const value = values[field]
  switch (field) {
    case 'title':
    case 'description':
    case 'sector':
    case 'target_market': {
      const { min, max } = LIMITS[field]
      return lengthError(value, min, max, true)
    }
    case 'assumptions':
      return lengthError(value, undefined, LIMITS.assumptions.max, false)
    case 'budget': {
      const number = parseNumber(value)
      if (number === null) return 'Ce champ est obligatoire.'
      if (Number.isNaN(number)) return 'Saisissez un montant valide.'
      if (number < 0) return 'Le budget doit être positif ou nul.'
      return undefined
    }
    case 'currency':
      return /^[A-Z]{3}$/.test(value) ? undefined : 'Choisissez une devise.'
    case 'horizon_months': {
      const number = parseNumber(value)
      const { min, max } = LIMITS.horizon_months
      if (number === null) return 'Ce champ est obligatoire.'
      if (Number.isNaN(number) || !Number.isInteger(number)) return 'Saisissez un nombre entier de mois.'
      if (number < min || number > max) return `Entre ${min} et ${max} mois.`
      return undefined
    }
  }
}

export function validate(values: ProjectFormValues): ProjectFormErrors {
  const errors: ProjectFormErrors = {}
  for (const field of FIELD_ORDER) {
    const error = validateField(field, values)
    if (error) errors[field] = error
  }
  return errors
}

/** Valid form values → API payload. */
export function toPayload(values: ProjectFormValues): ProjectCreate {
  const assumptions = values.assumptions.trim()
  return {
    title: values.title.trim(),
    description: values.description.trim(),
    sector: values.sector.trim(),
    target_market: values.target_market.trim(),
    budget: parseNumber(values.budget) ?? 0,
    currency: values.currency,
    horizon_months: parseNumber(values.horizon_months) ?? 12,
    assumptions: assumptions || null,
  }
}
