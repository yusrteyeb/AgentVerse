import { Link } from 'react-router-dom'
import { formatDateTime } from '../../api/labels'
import type { Project } from '../../api/types'
import { formatRelative } from '../../utils/relativeTime'
import { Badge } from '../Badge'

export function ProjectCard({ project }: { project: Project }) {
  const hasResult = project.overall_score !== null && project.verdict !== null
  return (
    <article className="project-card">
      <div className="project-card__top">
        <Badge kind="status" value={project.status} />
        {hasResult && (
          <span className="project-card__score" aria-label={`Score ${project.overall_score} sur 100`}>
            <strong>{project.overall_score}</strong>/100
          </span>
        )}
      </div>
      <h2 className="project-card__title">
        {/* The link covers the whole card (see .project-card__link::after). */}
        <Link to={`/projects/${encodeURIComponent(project.id)}`} className="project-card__link">
          {project.title}
        </Link>
      </h2>
      <p className="project-card__meta">
        {project.sector} · {project.target_market}
      </p>
      <div className="project-card__bottom">
        {project.verdict ? <Badge kind="verdict" value={project.verdict} /> : <span />}
        <time className="project-card__updated" dateTime={project.updated_at} title={formatDateTime(project.updated_at)}>
          Mis à jour {formatRelative(project.updated_at)}
        </time>
      </div>
    </article>
  )
}

export function ProjectCardSkeleton() {
  return (
    <div className="project-card project-card--skeleton" aria-hidden="true">
      <span className="skeleton skeleton--badge" />
      <span className="skeleton skeleton--title" />
      <span className="skeleton skeleton--line" />
      <span className="skeleton skeleton--line skeleton--short" />
    </div>
  )
}
