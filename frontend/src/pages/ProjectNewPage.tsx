import { useNavigate } from 'react-router-dom'
import { createProject } from '../api/projects'
import type { ProjectCreate } from '../api/types'
import { LinkButton } from '../components/Button'
import { Card } from '../components/Card'
import { ProjectForm } from '../components/projects/ProjectForm'

export function ProjectNewPage() {
  const navigate = useNavigate()

  const handleSubmit = async (payload: ProjectCreate) => {
    const project = await createProject(payload)
    navigate(`/projects/${encodeURIComponent(project.id)}`, { state: { flash: 'Projet créé.' } })
  }

  return (
    <>
      <div className="page-header">
        <h1>Nouveau projet</h1>
        <LinkButton to="/projects" variant="ghost">
          ← Retour aux projets
        </LinkButton>
      </div>
      <p className="page-intro muted">
        Décrivez votre projet aussi précisément que possible : les agents s’appuient sur ces informations pour leur
        analyse. Les champs marqués d’un astérisque (*) sont obligatoires.
      </p>
      <Card>
        <ProjectForm submitLabel="Créer le projet" cancelTo="/projects" onSubmit={handleSubmit} />
      </Card>
    </>
  )
}
