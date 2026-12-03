import { useId, useState } from 'react'
import { AGENT_LABELS, scoreTone } from '../../api/labels'
import type { AgentName, AgentResult } from '../../api/types'
import { Badge } from '../Badge'
import { Spinner } from '../Spinner'
import { AgentDetails } from './AgentDetails'

const AGENT_DESCRIPTIONS: Record<AgentName, string> = {
  financial: 'Viabilité financière',
  technical: 'Faisabilité technique',
  market: 'Attractivité du marché',
  risk: 'Risques et mitigation',
}

interface AgentCardProps {
  agent: AgentName
  /** null while the analysis view is not loaded yet. */
  result: AgentResult | null
}

export function AgentCard({ agent, result }: AgentCardProps) {
  const [open, setOpen] = useState(false)
  const detailsId = useId()
  const status = result?.status ?? 'PENDING'

  return (
    <article className={`agent-card agent-card--${status.toLowerCase()}`} aria-busy={status === 'PENDING'}>
      <header className="agent-card__header">
        <div>
          <h3 className="agent-card__name">{AGENT_LABELS[agent]}</h3>
          <p className="agent-card__role">{AGENT_DESCRIPTIONS[agent]}</p>
        </div>
        {status === 'OK' && result?.score != null && (
          <span className={`agent-card__score agent-card__score--${scoreTone(result.score)}`}>
            <strong>{result.score}</strong>/100
          </span>
        )}
        {status === 'FAILED' && <Badge tone="danger">Échec</Badge>}
      </header>

      {status === 'PENDING' && (
        <div className="agent-card__pending">
          <Spinner size={18} label={`Agent ${AGENT_LABELS[agent]} : en attente`} />
          <span aria-hidden="true">En attente</span>
        </div>
      )}

      {status === 'FAILED' && (
        <p className="agent-card__error">{result?.error || 'Cet agent n’a pas pu terminer son analyse.'}</p>
      )}

      {status === 'OK' && result && (
        <>
          <p className="agent-card__summary">{result.summary}</p>
          <button
            type="button"
            className="agent-card__toggle"
            aria-expanded={open}
            aria-controls={detailsId}
            onClick={() => setOpen((value) => !value)}
          >
            {open ? 'Masquer le détail' : 'Voir le détail'}
            <span className="agent-card__chevron" aria-hidden="true">
              {open ? '▴' : '▾'}
            </span>
          </button>
          <div id={detailsId} hidden={!open}>
            {open && <AgentDetails result={result} />}
          </div>
        </>
      )}
    </article>
  )
}
