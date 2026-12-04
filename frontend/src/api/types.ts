// Types mirroring docs/ARCHITECTURE.md §4 and §5 (contracts/projects.openapi.yaml, contracts/synthesis.schema.json).

/** ISO-8601 date-time string (UTC), e.g. "2026-12-01T14:05:00+00:00". */
export type IsoDateTime = string

// ---------------------------------------------------------------- Projects Service (§4, §5.1)

export type ProjectStatus = 'DRAFT' | 'ANALYZING' | 'DONE' | 'FAILED'

export type Verdict = 'GO' | 'GO_WITH_CONDITIONS' | 'NO_GO'

/** Editable fields of a project (= ProjectBrief). */
export interface ProjectCreate {
  /** 3–120 chars */
  title: string
  /** 20–5000 chars */
  description: string
  /** 2–60 chars */
  sector: string
  /** 2–200 chars */
  target_market: string
  /** ≥ 0 */
  budget: number
  /** 3 uppercase letters, default "TND" */
  currency?: string
  /** 1–120, default 12 */
  horizon_months?: number
  /** ≤ 3000 chars */
  assumptions?: string | null
}

export interface Project {
  id: string
  title: string
  description: string
  sector: string
  target_market: string
  budget: number
  currency: string
  horizon_months: number
  assumptions: string | null
  status: ProjectStatus
  analysis_id: string | null
  report_id: string | null
  /** 0–100 */
  overall_score: number | null
  verdict: Verdict | null
  last_error: string | null
  created_at: IsoDateTime
  updated_at: IsoDateTime
}

export interface ProjectList {
  items: Project[]
  total: number
}

export interface ProjectListQuery {
  status?: ProjectStatus
  /** Case-insensitive search in title and description */
  q?: string
  /** 1–100, default 50 */
  limit?: number
  /** ≥ 0, default 0 */
  offset?: number
}

export interface AnalyzeAccepted {
  project_id: string
  analysis_id: string
  status: 'ANALYZING'
}

// ---------------------------------------------------------------- Orchestrator AnalysisView (§5.2)

export type AgentName = 'financial' | 'technical' | 'market' | 'risk'

export type Severity = 'LOW' | 'MEDIUM' | 'HIGH'

export type AgentStatus = 'PENDING' | 'OK' | 'FAILED'

export type AnalysisStatus = 'PENDING' | 'RUNNING' | 'DONE' | 'FAILED'

export interface Finding {
  title: string
  detail: string
  severity: Severity
}

export interface Metric {
  /** e.g. "break_even_months" (mandatory names per agent: §5.3) */
  name: string
  value: number
  /** currency code, "months", "%", "1-5", "count", "people" */
  unit: string
}

export interface AgentResult {
  agent: AgentName
  status: AgentStatus
  /** 0–100, higher = more favourable (risk: higher = safer) */
  score: number | null
  summary: string | null
  /** 0.0–1.0 */
  confidence: number | null
  findings: Finding[]
  recommendations: string[]
  metrics: Metric[]
  error: string | null
  duration_ms: number | null
}

export interface Synthesis {
  /** 0–100 */
  overall_score: number
  verdict: Verdict
  executive_summary: string
  /** ≤ 5 */
  key_risks: string[]
  /** ≤ 6 */
  next_steps: string[]
  missing_agents: AgentName[]
  /** weights renormalised over the agents with status OK */
  weights_used: Partial<Record<AgentName, number>>
}

export interface AnalysisView {
  analysis_id: string
  project_id: string
  status: AnalysisStatus
  created_at: IsoDateTime
  updated_at: IsoDateTime
  agents: Record<AgentName, AgentResult>
  synthesis: Synthesis | null
  /** null while running, on FAILED, or on DONE when report generation failed (error explains) */
  report_id: string | null
  error: string | null
}

// ---------------------------------------------------------------- report download

export interface ReportFile {
  blob: Blob
  filename: string
}
