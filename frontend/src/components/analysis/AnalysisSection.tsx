import { useState } from 'react'
import { getProject, startAnalysis } from '../../api/projects'
import { AGENT_ORDER, formatDateTime } from '../../api/labels'
import type { AnalysisView, Project } from '../../api/types'
import { useAnalysisPolling } from '../../hooks/useAnalysisPolling'
import { Button } from '../Button'
import { Card } from '../Card'
import { ErrorMessage } from '../ErrorMessage'
import { Notice } from '../Notice'
import { AgentCard } from './AgentCard'
import { ReportDownload } from './ReportDownload'
import { SynthesisPanel } from './SynthesisPanel'
import './analysis.css'

interface AnalysisSectionProps {
  project: Project
  /** Called with every fresher copy of the project (after launch, while polling). */
  onProjectChange: (project: Project) => void
}

function answeredCount(analysis: AnalysisView | null): number {
  if (!analysis) return 0
  return AGENT_ORDER.filter((agent) => analysis.agents[agent]?.status !== 'PENDING').length
}

export function AnalysisSection({ project, onProjectChange }: AnalysisSectionProps) {
  const analyzing = project.status === 'ANALYZING'
  const { analysis, reconnecting, gaveUp, retry } = useAnalysisPolling(
    project.id,
    analyzing,
    project.analysis_id,
    onProjectChange,
  )
  const [launching, setLaunching] = useState(false)
  const [launchError, setLaunchError] = useState<unknown>(null)

  const launch = async () => {
    setLaunching(true)
    setLaunchError(null)
    try {
      await startAnalysis(project.id)
      onProjectChange(await getProject(project.id)) // → ANALYZING, new analysis_id: polling starts
    } catch (error) {
      setLaunchError(error)
    } finally {
      setLaunching(false)
    }
  }

  const answered = answeredCount(analysis)
  const total = AGENT_ORDER.length
  const showAgents = analyzing || analysis !== null
  const launchLabel = project.status === 'DRAFT' ? 'Lancer l’analyse' : 'Relancer l’analyse'

  return (
    <Card className="analysis">
      <header className="analysis__header">
        <div>
          <h2 id="analysis-title" className="card__title">
            Analyse
          </h2>
          <StatusLine project={project} analysis={analysis} answered={answered} total={total} />
        </div>
        {!analyzing && (
          <Button onClick={launch} loading={launching} variant={project.status === 'DRAFT' ? 'primary' : 'secondary'}>
            {launching ? 'Lancement…' : launchLabel}
          </Button>
        )}
      </header>

      {launchError != null && (
        <ErrorMessage error={launchError} title="Impossible de lancer l’analyse" onRetry={launch} />
      )}

      {project.status === 'DRAFT' && analysis === null && (
        <p className="analysis__intro muted">
          Quatre agents IA (financier, technique, marché, risques) analysent votre projet en parallèle, puis une
          synthèse et un rapport PDF sont produits. Comptez quelques secondes à quelques minutes.
        </p>
      )}

      {analyzing && (
        <div className="analysis__progress">
          <div
            className="progress"
            role="progressbar"
            aria-label="Progression de l’analyse"
            aria-valuemin={0}
            aria-valuemax={total}
            aria-valuenow={answered}
            aria-valuetext={`${answered} agents sur ${total} ont répondu`}
          >
            <div className="progress__bar" style={{ width: `${Math.max(4, (answered / total) * 100)}%` }} />
          </div>
          {reconnecting && <p className="analysis__reconnecting">Connexion perdue, reconnexion…</p>}
          {gaveUp && (
            <ErrorMessage
              title="Suivi interrompu"
              error="Impossible de récupérer l’avancement de l’analyse après plusieurs tentatives."
              onRetry={retry}
            />
          )}
        </div>
      )}

      {project.status === 'FAILED' && (
        <ErrorMessage
          title="L’analyse a échoué"
          error={project.last_error || analysis?.error || 'L’analyse n’a pas pu aboutir.'}
        />
      )}

      {showAgents && (
        <div className="agent-grid">
          {AGENT_ORDER.map((agent) => (
            <AgentCard key={agent} agent={agent} result={analysis?.agents[agent] ?? null} />
          ))}
        </div>
      )}

      {analysis?.synthesis && project.status !== 'ANALYZING' && <SynthesisPanel synthesis={analysis.synthesis} />}

      {project.status === 'DONE' && (
        <div className="analysis__report">
          <h3>Rapport</h3>
          {project.report_id ? (
            <ReportDownload projectId={project.id} />
          ) : (
            <Notice tone="warning" title="Rapport indisponible">
              {project.last_error || analysis?.error || 'Le rapport PDF n’a pas pu être généré.'} Vous pouvez relancer
              l’analyse pour le générer.
            </Notice>
          )}
        </div>
      )}
    </Card>
  )
}

interface StatusLineProps {
  project: Project
  analysis: AnalysisView | null
  answered: number
  total: number
}

function StatusLine({ project, analysis, answered, total }: StatusLineProps) {
  let text: string
  switch (project.status) {
    case 'ANALYZING':
      text = analysis
        ? `Analyse en cours — ${answered}/${total} agents ont répondu`
        : 'Analyse en cours — démarrage des agents…'
      break
    case 'DONE':
      text = `Analyse terminée${analysis ? ` le ${formatDateTime(analysis.updated_at)}` : ''}`
      break
    case 'FAILED':
      text = 'L’analyse a échoué'
      break
    default:
      text = 'Aucune analyse lancée pour le moment'
  }
  return (
    <p className="analysis__status" role="status" aria-live="polite">
      {text}
    </p>
  )
}
