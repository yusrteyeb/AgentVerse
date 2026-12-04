import { useCallback, useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { listProjects } from '../api/projects'
import { STATUS_LABELS } from '../api/labels'
import type { ProjectList, ProjectStatus } from '../api/types'
import { Button, LinkButton } from '../components/Button'
import { EmptyState } from '../components/EmptyState'
import { ErrorMessage } from '../components/ErrorMessage'
import { Notice } from '../components/Notice'
import { Pagination } from '../components/Pagination'
import { ProjectCard, ProjectCardSkeleton } from '../components/projects/ProjectCard'
import { ProjectFilters } from '../components/projects/ProjectFilters'

const PAGE_SIZE = 12
const SEARCH_DEBOUNCE_MS = 300

interface ParamChanges {
  q?: string
  status?: string
  page?: number
}

interface Loaded {
  /** Which request this result answers. */
  key: string
  data: ProjectList | null
  error: unknown
}

function readStatus(value: string | null): ProjectStatus | '' {
  return value && value in STATUS_LABELS ? (value as ProjectStatus) : ''
}

function readPage(value: string | null): number {
  const page = Number(value)
  return Number.isInteger(page) && page >= 1 ? page : 1
}

export function ProjectsListPage() {
  const [params, setParams] = useSearchParams()
  const location = useLocation()
  const navigate = useNavigate()
  const q = params.get('q') ?? ''
  const status = readStatus(params.get('status'))
  const page = readPage(params.get('page'))
  const flash = (location.state as { flash?: string } | null)?.flash

  /** Update the query string. Changing a filter goes back to page 1 (replace); paging adds a history entry. */
  const updateParams = useCallback(
    (changes: ParamChanges) => {
      const paging = 'page' in changes
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev)
          for (const [key, value] of Object.entries(changes)) {
            if (value === '' || value === undefined || (key === 'page' && value === 1)) next.delete(key)
            else next.set(key, String(value))
          }
          if (!paging) next.delete('page')
          return next
        },
        { replace: !paging, state: null },
      )
    },
    [setParams],
  )

  // ---- search box: typed text, pushed to ?q= 300 ms after the last keystroke
  const [search, setSearch] = useState(q)
  const [syncedQ, setSyncedQ] = useState(q)
  const debounceTimer = useRef<number | undefined>(undefined)

  // The URL changed elsewhere (Back button, reset): show its query in the box.
  if (q !== syncedQ) {
    setSyncedQ(q)
    if (search.trim() !== q) setSearch(q)
  }

  const onSearchChange = (value: string) => {
    setSearch(value)
    window.clearTimeout(debounceTimer.current)
    debounceTimer.current = window.setTimeout(() => updateParams({ q: value.trim() }), SEARCH_DEBOUNCE_MS)
  }

  useEffect(() => () => window.clearTimeout(debounceTimer.current), [])

  // ---- data for the page described by the URL
  const [reloadCount, setReloadCount] = useState(0)
  const [loaded, setLoaded] = useState<Loaded | null>(null)
  const requestKey = JSON.stringify([q, status, page, reloadCount])

  useEffect(() => {
    const controller = new AbortController()
    listProjects(
      { q: q || undefined, status: status || undefined, limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE },
      controller.signal,
    )
      .then((data) => setLoaded({ key: requestKey, data, error: null }))
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setLoaded({ key: requestKey, data: null, error })
      })
    return () => controller.abort()
  }, [q, status, page, requestKey])

  const current = loaded?.key === requestKey ? loaded : null
  const loading = current === null
  const data = current?.data ?? null
  const error = current?.error ?? null
  const total = data?.total ?? 0
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE))

  // Past the last page (e.g. after deleting the last project of a page): go to the last page.
  useEffect(() => {
    if (data && data.items.length === 0 && total > 0 && page > pageCount) updateParams({ page: pageCount })
  }, [data, total, page, pageCount, updateParams])

  const hasFilters = q !== '' || status !== ''
  const resetFilters = () => {
    window.clearTimeout(debounceTimer.current)
    setSearch('')
    setParams(new URLSearchParams(), { replace: true })
  }

  let summary = ''
  if (data && total > 0) {
    summary = `${total} projet${total > 1 ? 's' : ''}`
    if (hasFilters) summary += total > 1 ? ' correspondants' : ' correspondant'
  }

  return (
    <>
      <div className="page-header">
        <h1>Mes projets</h1>
        <LinkButton to="/projects/new">+ Nouveau projet</LinkButton>
      </div>

      {flash && (
        <div className="page-notice">
          <Notice tone="success">{flash}</Notice>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => navigate(location.pathname + location.search, { replace: true, state: null })}
          >
            Fermer
          </Button>
        </div>
      )}

      <ProjectFilters
        search={search}
        status={status}
        onSearchChange={onSearchChange}
        onStatusChange={(value) => updateParams({ status: value })}
      />

      <p className="list-summary muted" aria-live="polite">
        {summary}
      </p>

      {error ? (
        <ErrorMessage
          error={error}
          title="Impossible de charger les projets"
          onRetry={() => setReloadCount((count) => count + 1)}
        />
      ) : loading ? (
        <div className="project-grid" aria-busy="true">
          <span className="visually-hidden" role="status">
            Chargement des projets…
          </span>
          {Array.from({ length: 6 }, (_, i) => (
            <ProjectCardSkeleton key={i} />
          ))}
        </div>
      ) : total === 0 && !hasFilters ? (
        <EmptyState
          title="Aucun projet pour l'instant"
          message="Décrivez votre idée de startup : quatre agents IA analyseront sa faisabilité financière, technique, commerciale et ses risques."
          action={<LinkButton to="/projects/new">Créer mon premier projet</LinkButton>}
        />
      ) : data && data.items.length === 0 ? (
        <EmptyState
          title="Aucun résultat"
          message="Aucun projet ne correspond à ces critères de recherche."
          action={
            <Button variant="secondary" onClick={resetFilters}>
              Réinitialiser les filtres
            </Button>
          }
        />
      ) : (
        <>
          <ul className="project-grid" aria-label="Projets">
            {data?.items.map((project) => (
              <li key={project.id}>
                <ProjectCard project={project} />
              </li>
            ))}
          </ul>
          <Pagination page={page} pageCount={pageCount} onChange={(next) => updateParams({ page: next })} />
        </>
      )}
    </>
  )
}
