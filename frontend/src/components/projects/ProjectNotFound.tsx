import { LinkButton } from '../Button'
import { EmptyState } from '../EmptyState'

export function ProjectNotFound() {
  return (
    <EmptyState
      title="Projet introuvable"
      message="Ce projet n’existe pas ou a été supprimé."
      action={<LinkButton to="/projects">← Retour à mes projets</LinkButton>}
    />
  )
}
