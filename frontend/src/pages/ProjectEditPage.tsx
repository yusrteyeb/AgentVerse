import { useNavigate, useParams } from 'react-router-dom'
import { updateProject } from '../api/projects'
import type { ProjectCreate } from '../api/types'
import { LinkButton } from '../components/Button'
import { Card } from '../components/Card'
import { ErrorMessage } from '../components/ErrorMessage'
import { Notice } from '../components/Notice'
import { Spinner } from '../components/Spinner'
import { ProjectForm } from '../components/projects/ProjectForm'
import { ProjectNotFound } from '../components/projects/ProjectNotFound'
import { useProject } from '../hooks/useProject'

export function ProjectEditPage() {
  const { id = '' } = useParams()
  const navigate = useNavigate()
  const { project, loading, error, notFound, reload } = useProject(id)
  const detailPath = `/projects/${encodeURIComponent(id)}`

  if (loading) return <Spinner block label="Chargement du projet…" />
  if (notFound) return <ProjectNotFound />
  if (error || !project) return <ErrorMessage error={error} title="Impossible de charger le projet" onRetry={reload} />

  const analyzing = project.status === 'ANALYZING'

  const handleSubmit = async (payload: ProjectCreate) => {
    await updateProject(project.id, payload)
    navigate(detailPath, { state: { flash: 'Modifications enregistrées.' } })
  }

  return (
    <>
      <div className="page-header">
        <h1>Modifier le projet</h1>
        <LinkButton to={detailPath} variant="ghost">
          ← Retour au projet
        </LinkButton>
      </div>
      {analyzing && (
        <div className="page-notice">
          <Notice tone="warning" title="Analyse en cours">
            Ce projet est en cours d’analyse : il ne peut pas être modifié avant la fin de l’analyse.
          </Notice>
        </div>
      )}
      <Card>
        {/* key: re-initialise the form if the project is reloaded */}
        <ProjectForm
          key={project.updated_at}
          project={project}
          submitLabel="Enregistrer les modifications"
          cancelTo={detailPath}
          disabled={analyzing}
          onSubmit={handleSubmit}
        />
      </Card>
    </>
  )
}
