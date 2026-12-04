// French labels and value formatting for the UI (docs/ARCHITECTURE.md §6 for verdict labels).
import type { AgentName, AnalysisStatus, Metric, ProjectStatus, Severity, Verdict } from './types'

export type Tone = 'neutral' | 'info' | 'success' | 'warning' | 'danger'

export const STATUS_LABELS: Record<ProjectStatus, string> = {
  DRAFT: 'Brouillon',
  ANALYZING: 'En analyse',
  DONE: 'Terminé',
  FAILED: 'Échec',
}

export const STATUS_TONES: Record<ProjectStatus, Tone> = {
  DRAFT: 'neutral',
  ANALYZING: 'info',
  DONE: 'success',
  FAILED: 'danger',
}

export const ANALYSIS_STATUS_LABELS: Record<AnalysisStatus, string> = {
  PENDING: 'En attente',
  RUNNING: 'En cours',
  DONE: 'Terminée',
  FAILED: 'Échec',
}

export const VERDICT_LABELS: Record<Verdict, string> = {
  GO: 'Favorable',
  GO_WITH_CONDITIONS: 'Favorable sous conditions',
  NO_GO: 'Défavorable',
}

export const VERDICT_TONES: Record<Verdict, Tone> = {
  GO: 'success',
  GO_WITH_CONDITIONS: 'warning',
  NO_GO: 'danger',
}

export const AGENT_ORDER: readonly AgentName[] = ['financial', 'technical', 'market', 'risk']

export const AGENT_LABELS: Record<AgentName, string> = {
  financial: 'Financier',
  technical: 'Technique',
  market: 'Marché',
  risk: 'Risques',
}

export const SEVERITY_LABELS: Record<Severity, string> = {
  LOW: 'Faible',
  MEDIUM: 'Moyen',
  HIGH: 'Élevé',
}

export const SEVERITY_TONES: Record<Severity, Tone> = {
  LOW: 'success',
  MEDIUM: 'warning',
  HIGH: 'danger',
}

/** Form field labels (also used to turn 422 validation errors into readable messages). */
export const FIELD_LABELS: Record<string, string> = {
  title: 'Titre',
  description: 'Description',
  sector: 'Secteur',
  target_market: 'Marché cible',
  budget: 'Budget',
  currency: 'Devise',
  horizon_months: 'Horizon (mois)',
  assumptions: 'Hypothèses',
  status: 'Statut',
  q: 'Recherche',
  limit: 'Limite',
  offset: 'Décalage',
}

/** Mandatory metrics of §5.3 (same labels as the PDF report). */
export const METRIC_LABELS: Record<string, string> = {
  initial_investment: 'Investissement initial',
  monthly_operating_cost: "Coûts d'exploitation mensuels",
  revenue_year1: "Chiffre d'affaires (année 1)",
  break_even_months: 'Point mort',
  roi_3y: 'Retour sur investissement à 3 ans',
  complexity: 'Complexité technique',
  team_size: "Taille de l'équipe",
  mvp_duration: 'Durée de réalisation du MVP',
  tech_readiness: 'Maturité technologique',
  tam: 'Marché total (TAM)',
  sam: 'Marché adressable (SAM)',
  som: 'Marché atteignable (SOM)',
  competitors_count: 'Concurrents identifiés',
  demand_level: 'Niveau de demande',
  high_risks: 'Risques élevés',
  medium_risks: 'Risques moyens',
  low_risks: 'Risques faibles',
  residual_risk: 'Risque résiduel',
}

export function metricLabel(name: string): string {
  if (METRIC_LABELS[name]) return METRIC_LABELS[name]
  const text = name.replace(/_/g, ' ').trim()
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : '—'
}

// ---------------------------------------------------------------- number / date formatting

const numberFormats = new Map<number, Intl.NumberFormat>()

/** "1 234 567,5" (French grouping, decimal comma). */
export function formatNumber(value: number, maxFractionDigits = 1): string {
  let format = numberFormats.get(maxFractionDigits)
  if (!format) {
    format = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: maxFractionDigits })
    numberFormats.set(maxFractionDigits, format)
  }
  return format.format(value)
}

/** "50 000 TND" — whole units, whatever the currency's minor unit (TND has 3 decimals). */
export function formatMoney(value: number, currency: string): string {
  return `${formatNumber(Math.round(value), 0)} ${currency}`
}

const PLAIN_UNITS: Record<string, (value: number) => string> = {
  '%': (v) => `${formatNumber(v)} %`,
  months: (v) => `${formatNumber(v)} mois`,
  people: (v) => `${formatNumber(v)} ${v === 1 ? 'personne' : 'personnes'}`,
  '1-5': (v) => `${formatNumber(v)} / 5`,
  count: (v) => formatNumber(v, 0),
  '': (v) => formatNumber(v),
}

/** Format a metric value by its unit (§5.3): currency, %, mois, personnes, /5, count. */
export function formatMetric(metric: Pick<Metric, 'value' | 'unit'>): string {
  const unit = (metric.unit ?? '').trim()
  if (/^[A-Z]{3}$/.test(unit)) return formatMoney(metric.value, unit)
  const formatter = PLAIN_UNITS[unit]
  return formatter ? formatter(metric.value) : `${formatNumber(metric.value)} ${unit}`
}

/** Same bands as the verdict thresholds (§6): ≥ 70 success, 50–69 warning, < 50 danger. */
export function scoreTone(score: number): Tone {
  if (score >= 70) return 'success'
  if (score >= 50) return 'warning'
  return 'danger'
}

/** 2450 → "2,5 s" */
export function formatDuration(ms: number | null | undefined): string {
  if (ms == null) return '—'
  return ms < 1000 ? `${formatNumber(ms, 0)} ms` : `${formatNumber(ms / 1000, 1)} s`
}

/** 0.82 → "82 %" */
export function formatConfidence(confidence: number | null | undefined): string {
  return confidence == null ? '—' : `${formatNumber(Math.round(confidence * 100), 0)} %`
}

const dateTimeFormat = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'long', timeStyle: 'short' })
const dateFormat = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium' })

/** "1 décembre 2026 à 14:05" (local time). */
export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? '—' : dateTimeFormat.format(date)
}

/** "1 déc. 2026" */
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? '—' : dateFormat.format(date)
}
