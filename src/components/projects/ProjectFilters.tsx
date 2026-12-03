import { STATUS_LABELS } from '../../api/labels'
import type { ProjectStatus } from '../../api/types'

const STATUSES = Object.keys(STATUS_LABELS) as ProjectStatus[]

interface ProjectFiltersProps {
  search: string
  status: ProjectStatus | ''
  onSearchChange: (value: string) => void
  onStatusChange: (value: ProjectStatus | '') => void
}

export function ProjectFilters({ search, status, onSearchChange, onStatusChange }: ProjectFiltersProps) {
  return (
    <div className="filters" role="search">
      <div className="filters__search">
        <label htmlFor="project-search" className="filters__label">
          Rechercher
        </label>
        <input
          id="project-search"
          type="search"
          placeholder="Titre ou description…"
          value={search}
          onChange={(event) => onSearchChange(event.target.value)}
        />
      </div>
      <div className="filters__status">
        <label htmlFor="project-status" className="filters__label">
          Statut
        </label>
        <select
          id="project-status"
          value={status}
          onChange={(event) => onStatusChange(event.target.value as ProjectStatus | '')}
        >
          <option value="">Tous</option>
          {STATUSES.map((value) => (
            <option key={value} value={value}>
              {STATUS_LABELS[value]}
            </option>
          ))}
        </select>
      </div>
    </div>
  )
}
