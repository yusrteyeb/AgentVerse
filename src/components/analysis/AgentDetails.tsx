import {
  formatConfidence,
  formatDuration,
  formatMetric,
  metricLabel,
} from '../../api/labels'
import type { AgentResult, Severity } from '../../api/types'
import { Badge } from '../Badge'

const SEVERITY_RANK: Record<Severity, number> = { HIGH: 0, MEDIUM: 1, LOW: 2 }

/** Expanded content of an OK agent card: metrics, findings, recommendations, confidence, duration. */
export function AgentDetails({ result }: { result: AgentResult }) {
  const isRisk = result.agent === 'risk'
  const findings = [...result.findings].sort((a, b) => SEVERITY_RANK[a.severity] - SEVERITY_RANK[b.severity])

  return (
    <div className="agent-details">
      <h4 className="agent-details__heading">Indicateurs</h4>
      {result.metrics.length > 0 ? (
        <dl className="metric-list">
          {result.metrics.map((metric) => (
            <div key={metric.name}>
              <dt>{metricLabel(metric.name)}</dt>
              <dd>{formatMetric(metric)}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <p className="muted">—</p>
      )}

      <h4 className="agent-details__heading">{isRisk ? 'Risques identifiés' : 'Constats'}</h4>
      {findings.length > 0 ? (
        <ul className="finding-list">
          {findings.map((finding, index) => (
            <li key={`${finding.title}-${index}`}>
              <div className="finding-list__title">
                <Badge kind="severity" value={finding.severity} />
                <strong>{finding.title}</strong>
              </div>
              {finding.detail && <p>{finding.detail}</p>}
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted">—</p>
      )}

      <h4 className="agent-details__heading">{isRisk ? 'Mesures de réduction' : 'Recommandations'}</h4>
      {result.recommendations.length > 0 ? (
        <ul className="recommendation-list">
          {result.recommendations.map((text, index) => (
            <li key={index}>{text}</li>
          ))}
        </ul>
      ) : (
        <p className="muted">—</p>
      )}

      <p className="agent-details__footer muted">
        Confiance : {formatConfidence(result.confidence)} · Durée : {formatDuration(result.duration_ms)}
      </p>
    </div>
  )
}
