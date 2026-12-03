import { formatDateTime, formatMoney } from '../../api/labels'
import type { Project } from '../../api/types'
import { Card } from '../Card'

/** All fields of a project, read-only. */
export function ProjectInfo({ project }: { project: Project }) {
  return (
    <div className="project-info">
      <Card title="Description" headingLevel={2}>
        <p className="prose">{project.description}</p>
      </Card>

      <Card title="Informations" headingLevel={2}>
        <dl className="info-list">
          <div>
            <dt>Secteur</dt>
            <dd>{project.sector}</dd>
          </div>
          <div>
            <dt>Marché cible</dt>
            <dd>{project.target_market}</dd>
          </div>
          <div>
            <dt>Budget</dt>
            <dd>{formatMoney(project.budget, project.currency)}</dd>
          </div>
          <div>
            <dt>Horizon</dt>
            <dd>{project.horizon_months} mois</dd>
          </div>
          <div>
            <dt>Créé le</dt>
            <dd>
              <time dateTime={project.created_at}>{formatDateTime(project.created_at)}</time>
            </dd>
          </div>
          <div>
            <dt>Mis à jour le</dt>
            <dd>
              <time dateTime={project.updated_at}>{formatDateTime(project.updated_at)}</time>
            </dd>
          </div>
        </dl>
      </Card>

      <Card title="Hypothèses" headingLevel={2}>
        {project.assumptions ? (
          <p className="prose">{project.assumptions}</p>
        ) : (
          <p className="muted">Aucune hypothèse renseignée.</p>
        )}
      </Card>
    </div>
  )
}
