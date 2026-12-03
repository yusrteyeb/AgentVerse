import { AGENT_LABELS } from '../../api/labels'
import type { Synthesis } from '../../api/types'
import { Badge } from '../Badge'
import { Notice } from '../Notice'
import { ScoreGauge } from './ScoreGauge'

export function SynthesisPanel({ synthesis }: { synthesis: Synthesis }) {
  const missing = synthesis.missing_agents.map((agent) => AGENT_LABELS[agent] ?? agent)

  return (
    <section className="synthesis" aria-labelledby="synthesis-title">
      <h3 id="synthesis-title" className="synthesis__title">
        Synthèse
      </h3>

      <div className="synthesis__top">
        <ScoreGauge score={synthesis.overall_score} />
        <div className="synthesis__verdict">
          <span className="synthesis__label">Verdict</span>
          <span className="synthesis__badge">
            <Badge kind="verdict" value={synthesis.verdict} />
          </span>
          <p className="synthesis__summary">{synthesis.executive_summary}</p>
        </div>
      </div>

      {missing.length > 0 && (
        <Notice tone="warning" title="Analyse partielle">
          Les agents suivants n’ont pas répondu : {missing.join(', ')}. Le score est calculé sur les autres agents.
        </Notice>
      )}

      <div className="synthesis__lists">
        <div>
          <h4>Risques clés</h4>
          {synthesis.key_risks.length > 0 ? (
            <ul className="key-risks">
              {synthesis.key_risks.map((risk, index) => (
                <li key={index}>{risk}</li>
              ))}
            </ul>
          ) : (
            <p className="muted">Aucun risque majeur identifié.</p>
          )}
        </div>
        <div>
          <h4>Prochaines étapes</h4>
          {synthesis.next_steps.length > 0 ? (
            <ol className="next-steps">
              {synthesis.next_steps.map((step, index) => (
                <li key={index}>{step}</li>
              ))}
            </ol>
          ) : (
            <p className="muted">—</p>
          )}
        </div>
      </div>
    </section>
  )
}
