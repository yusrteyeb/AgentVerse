import { LinkButton } from '../components/Button'
import { EmptyState } from '../components/EmptyState'

export function NotFoundPage() {
  return (
    <EmptyState
      title="Page introuvable"
      message="L’adresse demandée n’existe pas ou a été déplacée."
      action={<LinkButton to="/projects">Voir les projets</LinkButton>}
    />
  )
}
