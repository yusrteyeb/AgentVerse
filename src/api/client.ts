// Minimal typed fetch wrapper around the Projects Service API.
import { FIELD_LABELS } from './labels'

export const API_BASE = (import.meta.env.VITE_API_BASE ?? '/api').replace(/\/+$/, '')

/** Error thrown for any non-2xx answer (status 0 = network error / server unreachable). */
export class ApiError extends Error {
  readonly status: number
  readonly detail: string
  /** 422 only: French message per field name (e.g. { title: 'au moins 3 caractères' }). */
  readonly fieldErrors: Record<string, string>

  constructor(status: number, detail: string, fieldErrors: Record<string, string> = {}) {
    super(detail)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
    this.fieldErrors = fieldErrors
  }
}

interface ValidationIssue {
  loc?: (string | number)[]
  msg?: string
  type?: string
  ctx?: Record<string, unknown>
}

/** Turn one pydantic v2 issue into a French sentence when the type is known. */
function translateIssue(issue: ValidationIssue): string {
  const ctx = issue.ctx ?? {}
  switch (issue.type) {
    case 'missing':
      return 'champ obligatoire'
    case 'string_too_short':
      return `au moins ${ctx.min_length} caractère${Number(ctx.min_length) > 1 ? 's' : ''}`
    case 'string_too_long':
      return `au plus ${ctx.max_length} caractères`
    case 'greater_than_equal':
      return `doit être supérieur ou égal à ${ctx.ge}`
    case 'greater_than':
      return `doit être supérieur à ${ctx.gt}`
    case 'less_than_equal':
      return `doit être inférieur ou égal à ${ctx.le}`
    case 'less_than':
      return `doit être inférieur à ${ctx.lt}`
    case 'string_pattern_mismatch':
      return 'format invalide'
    case 'int_parsing':
    case 'int_from_float':
    case 'int_type':
      return 'doit être un nombre entier'
    case 'float_parsing':
    case 'float_type':
    case 'finite_number':
      return 'doit être un nombre'
    case 'enum':
    case 'literal_error':
      return 'valeur non autorisée'
    default:
      return issue.msg ?? 'valeur invalide'
  }
}

/** Field key of a pydantic `loc` (["body", "title"] → "title"). */
function fieldKey(loc: (string | number)[] | undefined): string | null {
  const name = [...(loc ?? [])].reverse().find((part) => typeof part === 'string' && part !== 'body' && part !== 'query')
  return typeof name === 'string' ? name : null
}

/** FastAPI `detail`: a string, or a list of validation issues (422) → one readable message. */
export function formatDetail(detail: unknown): string | null {
  if (typeof detail === 'string') return translateDetail(detail)
  if (Array.isArray(detail)) {
    const messages = detail.map((issue: ValidationIssue) => {
      const key = fieldKey(issue.loc)
      const text = translateIssue(issue)
      return key ? `${FIELD_LABELS[key] ?? key} : ${text}` : text
    })
    return messages.length ? messages.join(' · ') : null
  }
  return null
}

/** 422 `detail` list → { field: message } (first message per field). */
export function fieldErrorsOf(detail: unknown): Record<string, string> {
  const errors: Record<string, string> = {}
  if (!Array.isArray(detail)) return errors
  for (const issue of detail as ValidationIssue[]) {
    const key = fieldKey(issue.loc)
    if (key && !(key in errors)) {
      const text = translateIssue(issue)
      errors[key] = text.charAt(0).toUpperCase() + text.slice(1)
    }
  }
  return errors
}

/** The Projects Service answers in English (contracts/projects.openapi.yaml); the UI is French. */
const KNOWN_DETAILS: Record<string, string> = {
  'Project not found': 'Projet introuvable.',
  'Project is being analyzed': 'Le projet est en cours d’analyse : cette action est impossible pour le moment.',
  'Orchestrator unavailable': 'Le service d’analyse est indisponible. Réessayez dans un instant.',
  'No analysis for this project': 'Aucune analyse n’a encore été lancée pour ce projet.',
  'Analysis not found': 'L’analyse est introuvable.',
  'No report for this project': 'Aucun rapport n’est disponible pour ce projet.',
  'Report not found': 'Le rapport est introuvable.',
  'Report service unavailable': 'Le service de rapports est indisponible. Réessayez dans un instant.',
}

export function translateDetail(detail: string): string {
  return KNOWN_DETAILS[detail] ?? detail
}

const STATUS_MESSAGES: Record<number, string> = {
  400: 'Requête invalide.',
  401: 'Accès refusé.',
  404: 'Ressource introuvable.',
  409: 'Action impossible dans l’état actuel du projet.',
  422: 'Certains champs sont invalides.',
  500: 'Erreur interne du serveur.',
  502: 'Un service distant est indisponible. Réessayez dans un instant.',
  503: 'Service momentanément indisponible.',
}

async function toApiError(response: Response): Promise<ApiError> {
  let detail: string | null = null
  let fieldErrors: Record<string, string> = {}
  try {
    const body: unknown = await response.json()
    if (body && typeof body === 'object' && 'detail' in body) {
      const raw = (body as { detail: unknown }).detail
      detail = formatDetail(raw)
      fieldErrors = fieldErrorsOf(raw)
    }
  } catch {
    // not JSON (e.g. proxy error page)
  }
  return new ApiError(response.status, detail ?? STATUS_MESSAGES[response.status] ?? `Erreur ${response.status}.`, fieldErrors)
}

export interface ApiRequestInit extends Omit<RequestInit, 'body'> {
  /** JSON body (serialised, sets Content-Type). */
  json?: unknown
  body?: BodyInit | null
}

/** Low-level call: returns the Response for 2xx, throws ApiError otherwise. */
export async function apiRequest(path: string, init: ApiRequestInit = {}): Promise<Response> {
  const { json, headers, ...rest } = init
  const finalHeaders = new Headers(headers)
  if (!finalHeaders.has('Accept')) finalHeaders.set('Accept', 'application/json')
  let body = rest.body
  if (json !== undefined) {
    finalHeaders.set('Content-Type', 'application/json')
    body = JSON.stringify(json)
  }

  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, { ...rest, headers: finalHeaders, body })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError(0, 'Impossible de joindre le serveur. Vérifiez votre connexion ou réessayez plus tard.')
  }
  if (!response.ok) throw await toApiError(response)
  return response
}

/** Typed JSON call. 204 No Content resolves to `undefined`. */
export async function apiFetch<T>(path: string, init: ApiRequestInit = {}): Promise<T> {
  const response = await apiRequest(path, init)
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

/** Build "?a=1&b=x" from defined, non-empty values. */
export function toQuery(params: Record<string, string | number | undefined | null>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') search.set(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}
