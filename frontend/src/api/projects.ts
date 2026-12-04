// Projects Service endpoints (contracts/projects.openapi.yaml).
import { apiFetch, apiRequest, toQuery } from './client'
import type {
  AnalysisView,
  AnalyzeAccepted,
  Project,
  ProjectCreate,
  ProjectList,
  ProjectListQuery,
  ReportFile,
} from './types'

const enc = encodeURIComponent

export function listProjects(query: ProjectListQuery = {}, signal?: AbortSignal): Promise<ProjectList> {
  return apiFetch<ProjectList>(`/projects${toQuery({ ...query })}`, { signal })
}

export function getProject(id: string, signal?: AbortSignal): Promise<Project> {
  return apiFetch<Project>(`/projects/${enc(id)}`, { signal })
}

export function createProject(data: ProjectCreate): Promise<Project> {
  return apiFetch<Project>('/projects', { method: 'POST', json: data })
}

/** Full replace of the editable fields (409 while ANALYZING). */
export function updateProject(id: string, data: ProjectCreate): Promise<Project> {
  return apiFetch<Project>(`/projects/${enc(id)}`, { method: 'PUT', json: data })
}

/** 204 (409 while ANALYZING). */
export function deleteProject(id: string): Promise<void> {
  return apiFetch<void>(`/projects/${enc(id)}`, { method: 'DELETE' })
}

/** 202 → project becomes ANALYZING (409 if already analyzing, 502 if the orchestrator is down). */
export function startAnalysis(id: string): Promise<AnalyzeAccepted> {
  return apiFetch<AnalyzeAccepted>(`/projects/${enc(id)}/analyze`, { method: 'POST' })
}

/** AnalysisView proxied from the Orchestrator (404 if the project has no analysis yet). */
export function getAnalysis(id: string, signal?: AbortSignal): Promise<AnalysisView> {
  return apiFetch<AnalysisView>(`/projects/${enc(id)}/analysis`, { signal })
}

/** `attachment; filename="x.pdf"` or RFC 5987 `filename*=UTF-8''x.pdf` → "x.pdf". */
export function filenameFromDisposition(header: string | null): string | null {
  if (!header) return null
  const extended = /filename\*\s*=\s*([^']*)'[^']*'([^;]+)/i.exec(header)
  if (extended) {
    try {
      return decodeURIComponent(extended[2].trim().replace(/^"|"$/g, ''))
    } catch {
      // fall through to the plain filename
    }
  }
  const plain = /filename\s*=\s*("([^"]*)"|[^;]+)/i.exec(header)
  const value = plain ? (plain[2] ?? plain[1]).trim() : ''
  return value || null
}

/** The PDF report as a Blob + its file name (404 no report, 502 report service down). */
export async function downloadReport(id: string): Promise<ReportFile> {
  const response = await apiRequest(`/projects/${enc(id)}/report`, { headers: { Accept: 'application/pdf' } })
  const filename = filenameFromDisposition(response.headers.get('Content-Disposition')) ?? `rapport-${id}.pdf`
  return { blob: await response.blob(), filename }
}
