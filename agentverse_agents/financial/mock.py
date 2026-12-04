"""Deterministic financial heuristics (mock mode).

The investment is estimated from what this kind of project typically needs (common/heuristics.py: sector,
scale, advanced technologies), then compared to the declared budget. Break-even and ROI follow from the
revenue level, so the figures stay coherent with each other.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..common.base import format_amount, seed_from
from ..common.heuristics import typical_need
from ..common.models import AgentOutput, Finding, Metric, ProjectBrief, Severity

UNDERFUNDING_RATIO = 0.9  # budget below 90 % of the estimated investment = under-funded
# (funding ratio upper bound, score penalty): the further below the need, the heavier the penalty.
FUNDING_PENALTIES = ((0.25, 35), (0.6, 22), (0.9, 12), (1.0, 4))

# Owner hypotheses such as « 120 réparations par mois à 25 TND » or « panier moyen de 180 TND ; 300 commandes
# par mois ». Only this simple volume x price shape is read; anything else falls back to the heuristic.
MONTHLY_VOLUME = re.compile(r"(\d[\d\u00a0\u202f ]*)\s+[^\d;.,]{1,40}?\s+par\s+mois", re.IGNORECASE)
UNIT_PRICE = re.compile(r"(\d[\d\u00a0\u202f ]*(?:[.,]\d+)?)\s*(?:TND|DT|dinars?|€|EUR|euros?)\b", re.IGNORECASE)
YEAR_TWO = re.compile(r"deuxième année|2e année|année 2|an 2", re.IGNORECASE)
PRUDENCE = 0.7  # owner figures are taken with a 30 % haircut
RAMP_YEAR1 = 0.6  # first-year average vs the stated monthly level
RAMP_YEAR1_FROM_YEAR2 = 0.35  # when the stated level is for year 2
VARIABLE_COST_RATE = 0.35  # purchases, shipping, commissions... as a share of revenue


@dataclass(frozen=True)
class OwnerRevenue:
    monthly: float  # stated monthly revenue (volume x price)
    year1: float  # prudent first-year revenue
    description: str


def _number(text: str) -> float:
    return float(re.sub(r"[\s\u00a0\u202f]", "", text).replace(",", "."))


def owner_revenue(brief: ProjectBrief) -> OwnerRevenue | None:
    text = brief.assumptions or ""
    volume, price = MONTHLY_VOLUME.search(text), UNIT_PRICE.search(text)
    if volume is None or price is None:
        return None
    if volume.start(1) == price.start(1):  # « 3 000 TND par mois »: already a monthly amount
        monthly, shape = _number(price.group(1)), f"{format_amount(_number(price.group(1)), brief.currency)} par mois"
    else:
        qty, unit = _number(volume.group(1)), _number(price.group(1))
        monthly, shape = qty * unit, f"{qty:g} × {format_amount(unit, brief.currency)} par mois"
    if monthly <= 0:
        return None
    ramp = RAMP_YEAR1_FROM_YEAR2 if YEAR_TWO.search(text) else RAMP_YEAR1
    year1 = monthly * 12 * ramp * PRUDENCE
    description = (
        f"chiffre d'affaires dérivé des hypothèses du porteur ({shape}), avec une montée en charge de "
        f"{ramp:.0%} la première année et une décote de prudence de {1 - PRUDENCE:.0%}".replace("%", " %")
    )
    return OwnerRevenue(monthly=monthly, year1=year1, description=description)


def _round(value: float, step: float = 100.0) -> float:
    return float(round(value / step) * step)


def analyze(brief: ProjectBrief) -> AgentOutput:
    rng = seed_from(brief)
    cur = brief.currency
    horizon = max(1, brief.horizon_months)
    need = typical_need(brief)

    initial_investment = _round(need * rng.uniform(0.85, 1.2))
    fixed_monthly_cost = initial_investment * rng.uniform(0.05, 0.08)
    owner = owner_revenue(brief)
    if owner is not None:  # owner hypotheses first (prudent reading), variable costs on top of fixed costs
        revenue_year1 = _round(owner.year1)
        monthly_cost = _round(fixed_monthly_cost + VARIABLE_COST_RATE * owner.year1 / 12)
        revenue_factor = revenue_year1 / (monthly_cost * 12)
    else:  # no usable figures: heuristic revenue level (first-year revenue / annual costs)
        monthly_cost = _round(fixed_monthly_cost)
        revenue_factor = rng.uniform(0.7, 1.4) + (0.1 if brief.assumptions else 0.0)
        revenue_year1 = _round(monthly_cost * 12 * revenue_factor)
    # Stronger revenue -> earlier break-even (6 to 48 months) and better 3-year ROI.
    break_even = int(max(6, min(48, round(6 + (1.5 - revenue_factor) * 45))))
    roi_3y = round((36 - break_even) / 36 * 120 - 20 + rng.uniform(-8, 8), 1)

    funding_ratio = brief.budget / initial_investment if initial_investment else 0.0
    underfunded = funding_ratio < UNDERFUNDING_RATIO
    within_horizon = break_even <= horizon

    score = 85 - (break_even - 6) * 45 / 42
    if not within_horizon:
        score -= 10
    score -= next((penalty for bound, penalty in FUNDING_PENALTIES if funding_ratio < bound), 0)
    score = int(max(10, min(95, round(score + rng.uniform(-3, 3)))))

    findings: list[Finding] = []
    if underfunded:
        gap = initial_investment - brief.budget
        findings.append(Finding(
            title="Sous-financement du projet",
            detail=(
                f"L'investissement initial estimé ({format_amount(initial_investment, cur)}) dépasse le budget "
                f"déclaré ({format_amount(brief.budget, cur)}) d'environ {format_amount(gap, cur)}."
            ),
            severity=Severity.HIGH,
        ))
    elif brief.budget < initial_investment:
        findings.append(Finding(
            title="Budget juste au regard de l'investissement initial",
            detail=(
                f"Le budget déclaré ({format_amount(brief.budget, cur)}) couvre presque l'investissement initial "
                f"estimé ({format_amount(initial_investment, cur)}) mais ne laisse aucune marge de sécurité."
            ),
            severity=Severity.MEDIUM,
        ))
    else:
        findings.append(Finding(
            title="Budget cohérent avec l'investissement initial",
            detail=(
                f"Le budget déclaré ({format_amount(brief.budget, cur)}) couvre l'investissement initial estimé "
                f"({format_amount(initial_investment, cur)})."
            ),
            severity=Severity.LOW,
        ))
    findings.append(Finding(
        title="Point mort " + ("dans l'horizon du projet" if within_horizon else "au-delà de l'horizon du projet"),
        detail=(
            f"Le point mort est estimé au mois {break_even}, pour un horizon d'analyse de {horizon} mois ; "
            f"ROI à 3 ans estimé à {roi_3y:.0f} %."
        ),
        # HIGH only when break-even is far out: beyond 1.5 x the horizon and beyond 2 years.
        severity=Severity.LOW if within_horizon and break_even <= 18 else
        Severity.MEDIUM if within_horizon or break_even <= max(1.5 * horizon, 24) else Severity.HIGH,
    ))
    findings.append(Finding(
        title="Hypothèses de calcul retenues",
        detail=(
            f"Estimation heuristique pour « {brief.title} » ({brief.sector or 'secteur non précisé'}) : "
            f"investissement fondé sur le besoin typique de ce type de projet (environ {format_amount(need, cur)}), "
            f"coûts mensuels de {format_amount(monthly_cost, cur)} et chiffre d'affaires de première année de "
            f"{format_amount(revenue_year1, cur)} ; "
            + (f"{owner.description} ; " if owner is not None
               else f"hypothèses du porteur prises en compte qualitativement (« {brief.assumptions} ») ; "
               if brief.assumptions else "aucune hypothèse chiffrée fournie par le porteur ; ")
            + "à confirmer par un plan financier détaillé."
        ),
        severity=Severity.LOW,  # an assumption statement, not a risk
    ))
    if revenue_year1 < monthly_cost * 12:
        findings.append(Finding(
            title="Première année déficitaire",
            detail=(
                f"Le chiffre d'affaires estimé de la première année ({format_amount(revenue_year1, cur)}) ne couvre pas "
                f"les coûts d'exploitation annuels ({format_amount(monthly_cost * 12, cur)})."
            ),
            severity=Severity.MEDIUM,
        ))

    recommendations = [
        f"Construire un plan de trésorerie mensuel sur {horizon} mois avec trois scénarios (prudent, central, optimiste).",
        f"Valider la politique de prix auprès d'un premier échantillon de clients du marché « {brief.target_market or 'cible'} ».",
        "Identifier les coûts fixes compressibles (locaux partagés, outils mutualisés) avant le lancement.",
    ]
    if underfunded:
        recommendations.insert(0, (
            "Compléter le financement (subventions, prêt d'honneur, business angels) ou réduire le périmètre "
            "du lancement pour couvrir l'écart de budget."
        ))
    else:
        recommendations.append("Conserver une réserve de trésorerie d'au moins six mois de coûts d'exploitation.")

    summary = (
        f"Sur la base d'estimations heuristiques, « {brief.title} » nécessite un investissement initial d'environ "
        f"{format_amount(initial_investment, cur)} et des coûts d'exploitation de {format_amount(monthly_cost, cur)} par mois. "
        f"Le chiffre d'affaires de la première année est estimé à {format_amount(revenue_year1, cur)}, "
        f"avec un point mort vers le mois {break_even} et un ROI à 3 ans de {roi_3y:.0f} %. "
        + (
            "Le budget déclaré apparaît insuffisant." if underfunded
            else "Le budget déclaré est juste, sans marge de sécurité." if brief.budget < initial_investment
            else "Le budget déclaré couvre le lancement."
        )
    )

    return AgentOutput(
        score=score,
        summary=summary,
        findings=findings,
        recommendations=recommendations,
        metrics=[
            Metric(name="initial_investment", value=initial_investment, unit=cur),
            Metric(name="monthly_operating_cost", value=monthly_cost, unit=cur),
            Metric(name="revenue_year1", value=revenue_year1, unit=cur),
            Metric(name="break_even_months", value=float(break_even), unit="months"),
            Metric(name="roi_3y", value=roi_3y, unit="%"),
        ],
        confidence=round(rng.uniform(0.45, 0.6), 2),
    )
