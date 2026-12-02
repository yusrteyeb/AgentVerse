"""Synthesis rules of ARCHITECTURE §6 — pure functions (except build_synthesis, which awaits the summarizer).

- Weights: financial 0.30, technical 0.25, market 0.25, risk 0.20, renormalised over the OK agents.
- overall_score = round(Σ weight × score) (half-up).
- Verdict: ≥ 70 GO, 50–69 GO_WITH_CONDITIONS, < 50 NO_GO; a GO becomes GO_WITH_CONDITIONS when the
  risk agent reported ≥ 2 HIGH findings.
- key_risks: ≤ 5 finding titles, HIGH then MEDIUM, risk agent first on ties, case-insensitive dedupe.
- next_steps: ≤ 6 recommendations, risk agent's mitigations first, case-insensitive dedupe.
- Fewer than MIN_AGENTS_OK OK agents → no synthesis (the analysis fails).
"""

from __future__ import annotations

import logging
import math
from collections.abc import Mapping
from typing import Protocol

from .config import AGENT_NAMES
from .schemas import AgentResult, AgentStatus, ProjectBrief, Severity, Synthesis, Verdict

logger = logging.getLogger(__name__)

WEIGHTS: dict[str, float] = {"financial": 0.30, "technical": 0.25, "market": 0.25, "risk": 0.20}
GO_THRESHOLD = 70
CONDITIONS_THRESHOLD = 50
HIGH_RISKS_CAP = 2
MAX_KEY_RISKS = 5
MAX_NEXT_STEPS = 6
# Tie order: the risk agent first, then the others in their usual order.
AGENT_PRIORITY = ("risk", "financial", "technical", "market")

VERDICT_LABELS = {
    Verdict.GO: "Favorable",
    Verdict.GO_WITH_CONDITIONS: "Favorable sous conditions",
    Verdict.NO_GO: "Défavorable",
}
AGENT_LABELS = {"financial": "financière", "technical": "technique", "market": "marché", "risk": "risques"}

Agents = Mapping[str, AgentResult]


def ok_agents(agents: Agents) -> dict[str, AgentResult]:
    """OK agents with a score, in the canonical order."""
    return {
        name: agents[name]
        for name in AGENT_NAMES
        if name in agents and agents[name].status is AgentStatus.OK and agents[name].score is not None
    }


def _round_half_up(value: float) -> int:
    # round(…, 6) first absorbs float noise from the renormalised weights (50.4999999… is really 50.5).
    return int(math.floor(round(value, 6) + 0.5))


def compute_scores(agents: Agents) -> tuple[int, dict[str, float], list[str]]:
    """(overall_score, weights_used, missing_agents). Requires at least one OK agent."""
    ok = ok_agents(agents)
    if not ok:
        raise ValueError("no OK agent to score")
    total = sum(WEIGHTS[name] for name in ok)
    weights = {name: WEIGHTS[name] / total for name in ok}
    overall = _round_half_up(sum(weights[name] * ok[name].score for name in ok))
    missing = [name for name in AGENT_NAMES if name not in ok]
    return overall, {name: round(w, 4) for name, w in weights.items()}, missing


def count_high(result: AgentResult | None) -> int:
    if result is None or result.status is not AgentStatus.OK:
        return 0
    return sum(f.severity is Severity.HIGH for f in result.findings)


def decide_verdict(overall_score: int, risk_result: AgentResult | None) -> Verdict:
    if overall_score >= GO_THRESHOLD:
        verdict = Verdict.GO
    elif overall_score >= CONDITIONS_THRESHOLD:
        verdict = Verdict.GO_WITH_CONDITIONS
    else:
        verdict = Verdict.NO_GO
    if verdict is Verdict.GO and count_high(risk_result) >= HIGH_RISKS_CAP:
        return Verdict.GO_WITH_CONDITIONS
    return verdict


def _dedupe(items: list[str], limit: int) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        text = item.strip()
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            out.append(text)
            if len(out) == limit:
                break
    return out


def select_key_risks(agents: Agents) -> list[str]:
    ok = ok_agents(agents)
    titles = [
        f.title
        for severity in (Severity.HIGH, Severity.MEDIUM)
        for name in AGENT_PRIORITY
        if name in ok
        for f in ok[name].findings
        if f.severity is severity
    ]
    return _dedupe(titles, MAX_KEY_RISKS)


def select_next_steps(agents: Agents) -> list[str]:
    ok = ok_agents(agents)
    recommendations = [rec for name in AGENT_PRIORITY if name in ok for rec in ok[name].recommendations]
    return _dedupe(recommendations, MAX_NEXT_STEPS)


def _quoted_list(items: list[str]) -> str:
    quoted = [f"« {i} »" for i in items]
    return quoted[0] if len(quoted) == 1 else ", ".join(quoted[:-1]) + " et " + quoted[-1]


def template_summary(project: ProjectBrief, agents: Agents, overall: int, verdict: Verdict) -> str:
    """4–6 French sentences built from the agents' scores and findings (no invented numbers)."""
    ok = ok_agents(agents)
    scores = ", ".join(f"{AGENT_LABELS[n]} {r.score}/100" for n, r in ok.items())
    best = max(ok, key=lambda n: ok[n].score)
    worst = min(ok, key=lambda n: ok[n].score)
    risks = select_key_risks(agents)[:2]
    steps = select_next_steps(agents)
    missing = [AGENT_LABELS[n] for n in AGENT_NAMES if n not in ok]

    sentences = [
        f"Le projet « {project.title} » ({project.sector}) obtient un score global de {overall}/100, "
        f"soit un avis « {VERDICT_LABELS[verdict]} ».",
        f"Les analyses spécialisées donnent les scores suivants : {scores}.",
        (f"La dimension {AGENT_LABELS[best]} est le principal point fort, tandis que la dimension "
         f"{AGENT_LABELS[worst]} appelle le plus de vigilance.") if best != worst
        else f"La dimension {AGENT_LABELS[best]} est la seule évaluée.",
        f"Les principaux risques identifiés sont {_quoted_list(risks)}." if len(risks) > 1
        else f"Le principal risque identifié est {_quoted_list(risks)}." if risks
        else "Aucun risque majeur n'a été signalé par les agents.",
    ]
    if missing:
        sentences.append(
            f"L'analyse {', '.join(missing)} n'a pas pu être réalisée ; le score est calculé sur les autres dimensions."
        )
    if steps:
        sentences.append(f"Première action recommandée : {steps[0].rstrip('.')}.")
    return " ".join(sentences[:6])


class Summarizer(Protocol):
    async def summarize(
        self, project: ProjectBrief, agents: Agents, overall: int, verdict: Verdict, key_risks: list[str]
    ) -> str: ...


async def build_synthesis(
    project: ProjectBrief,
    agents: Agents,
    summarizer: Summarizer | None = None,
    min_agents_ok: int = 3,
) -> Synthesis | None:
    """The §6 synthesis, or None when fewer than `min_agents_ok` agents are OK."""
    if len(ok_agents(agents)) < min_agents_ok:
        return None
    overall, weights, missing = compute_scores(agents)
    verdict = decide_verdict(overall, agents.get("risk"))
    key_risks = select_key_risks(agents)
    summary = None
    if summarizer is not None:
        try:
            summary = (await summarizer.summarize(project, agents, overall, verdict, key_risks)).strip()
        except Exception as exc:  # noqa: BLE001 - the summary must never fail the synthesis
            logger.warning("summarizer failed, using the template: %s", exc)
    return Synthesis(
        overall_score=overall,
        verdict=verdict,
        executive_summary=summary or template_summary(project, agents, overall, verdict),
        key_risks=key_risks,
        next_steps=select_next_steps(agents),
        missing_agents=missing,
        weights_used=weights,
    )
