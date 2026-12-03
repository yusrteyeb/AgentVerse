import { useState } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router-dom'
import { deleteProject } from '../api/projects'
import { Badge } from '../components/Badge'
import { Button, LinkButton } from '../components/Button'
import { AnalysisSection } from '../components/analysis/AnalysisSection'
import { ConfirmDialog } from '../components/ConfirmDialog'
import { ErrorMessage } from '../components/ErrorMessage'
import { Notice } from '../components/Notice'
import { Spinner } from '../components/Spinner'
import { ProjectInfo } from '../components/projects/ProjectInfo'
import { ProjectNotFound } from '../components/projects/ProjectNotFound'
import { useProject } from '../hooks/useProject'

export function ProjectDetailPage() {
  const { id = '' } = useParams()
  const navigate = useNavigate()
  const location = useLocation()
  const { project, loading, error, notFound, reload, setProject } = useProject(id)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [deleteError, setDeleteError] = useState<unknown>(null)
  const flash = (location.state as { flash?: string } | null)?.flash

  if (loading) return <Spinner block label="Chargement du projet…" />
  if (notFound) return <ProjectNotFound />
  if (error || !project) return <ErrorMessage error={error} title="Impossible de charger le projet" onRetry={reload} />

  const analyzing = project.status === 'ANALYZING'
  const lockedReason = 'Indisponible pendant l’analyse'

  const handleDelete = async () => {
    setDeleting(true)
    setDeleteError(null)
    try {
      await deleteProject(project.id)
      navigate('/projects', { replace: true, state: { flash: `Le projet « ${project.title} » a été supprimé.` } })
    } catch (err) {
      setDeleteError(err)
      setDeleting(false)
    }
  }

  const closeDialog = () => {
    setConfirmOpen(false)
    setDeleteError(null)
  }

  return (
    <>
      <div className="detail-header">
        <div className="detail-header__title">
          <Badge kind="status" value={project.status} />
          <h1>{project.title}</h1>
          <p className="muted">
            {project.sector} · {project.target_market}
          </p>
        </div>
        <div className="detail-header__actions">
          {analyzing ? (
            <Button variant="secondary" disabled title={lockedReason}>
              Modifier
            </Button>
          ) : (
            <LinkButton to={`/projects/${encodeURIComponent(project.id)}/edit`} variant="secondary">
              Modifier
            </LinkButton>
          )}
          <Button variant="danger" onClick={() => setConfirmOpen(true)} disabled={analyzing} title={analyzing ? lockedReason : undefined}>
            Supprimer
          </Button>
        </div>
      </div>

      {flash && (
        <div className="page-notice">
          <Notice tone="success">{flash}</Notice>
        </div>
      )}
      {analyzing && (
        <div className="page-notice">
          <Notice tone="info">Analyse en cours : la modification et la suppression sont bloquées jusqu’à la fin de l’analyse.</Notice>
        </div>
      )}

      <div className="detail-layout">
        <ProjectInfo project={project} />

        {/* Analysis launch, live agent progress, synthesis and PDF report */}
        <section id="analysis" aria-labelledby="analysis-title">
          <AnalysisSection project={project} onProjectChange={setProject} />
        </section>
      </div>

      <ConfirmDialog
        open={confirmOpen}
        title="Supprimer ce projet ?"
        confirmLabel="Supprimer définitivement"
        danger
        busy={deleting}
        error={deleteError ? <ErrorMessage error={deleteError} title="La suppression a échoué" /> : undefined}
        onConfirm={handleDelete}
        onCancel={closeDialog}
      >
        <p>
          Le projet « <strong>{project.title}</strong> » et ses résultats d’analyse seront supprimés. Cette action est
          irréversible.
        </p>
      </ConfirmDialog>
    </>
  )
}
