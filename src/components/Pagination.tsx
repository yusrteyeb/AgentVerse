import { Button } from './Button'

interface PaginationProps {
  /** 1-based */
  page: number
  pageCount: number
  onChange: (page: number) => void
}

export function Pagination({ page, pageCount, onChange }: PaginationProps) {
  if (pageCount <= 1) return null
  return (
    <nav className="pagination" aria-label="Pagination">
      <Button variant="secondary" size="sm" onClick={() => onChange(page - 1)} disabled={page <= 1}>
        ← Précédent
      </Button>
      <span className="pagination__info" aria-current="page">
        Page {page} sur {pageCount}
      </span>
      <Button variant="secondary" size="sm" onClick={() => onChange(page + 1)} disabled={page >= pageCount}>
        Suivant →
      </Button>
    </nav>
  )
}
