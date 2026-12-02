"""Deterministic market heuristics (mock mode): sector keywords, target breadth and budget."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from ..common.base import format_amount, seed_from
from ..common.heuristics import is_small_local
from ..common.models import AgentOutput, Finding, Metric, ProjectBrief, Severity


def _rx(*words: str) -> re.Pattern[str]:
    return re.compile(r"\b(?:" + "|".join(words) + r")\b", re.IGNORECASE)


@dataclass(frozen=True)
class Sector:
    label: str
    pattern: re.Pattern[str]
    tam: float  # order of magnitude of the total market, in project currency
    competitors: int  # typical number of direct competitors
    hot: bool  # sector with strong unmet needs
    competitor_types: str


SECTORS: tuple[Sector, ...] = (
    Sector("fintech", _rx("fintech", "paiement", "banque", "bancaire", "crédit", "assurance", "wallet"),
           500e6, 10, False, "banques et opérateurs historiques, portefeuilles mobiles, solutions informelles (espèces)"),
    Sector("e-commerce", _rx("e-commerce", "commerce", "boutique", "retail", "vente en ligne", "livraison"),
           400e6, 15, False, "plateformes de vente en ligne généralistes, commerces de proximité, réseaux sociaux"),
    Sector("santé", _rx("santé", "medtech", "médical", "médicale", "clinique", "patients?", "pharmacie"),
           300e6, 7, True, "cliniques et cabinets établis, solutions de télémédecine, dossiers papier"),
    Sector("tourisme", _rx("tourisme", "touristique", "hôtels?", "voyages?", "hébergement"),
           250e6, 12, False, "agences de voyage, plateformes internationales de réservation, offres directes des hôtels"),
    Sector("agritech", _rx("agritech", "agricole", "agriculture", "agriculteurs?", "fermes?", "irrigation"),
           200e6, 5, True, "intermédiaires et grossistes, coopératives, circuits informels"),
    Sector("edtech", _rx("edtech", "éducation", "formation", "école", "étudiants?", "apprentissage"),
           150e6, 9, True, "établissements de formation, plateformes de cours en ligne, cours particuliers"),
)
DEFAULT_SECTOR = Sector("services", re.compile(r"$^"), 100e6, 8, False,
                        "acteurs établis du secteur, solutions génériques, alternatives informelles")

BREADTH = (  # (label, pattern, SAM share range of the TAM)
    ("internationale", _rx("international", "internationale", "mondial", "monde", "afrique", "maghreb", "europe", "export"), (0.30, 0.50)),
    ("locale", _rx("tunis", "grand tunis", "sfax", "sousse", "région", "régional", "ville", "gouvernorat"), (0.05, 0.15)),
    ("nationale", _rx("tunisie", "tunisiens?", "tunisiennes?", "national", "nationale", "pays"), (0.15, 0.30)),
)
NEED = _rx("besoin", "besoins", "manque", "manquent", "manquer", "faute de", "difficulté", "difficultés", "problème",
           "problèmes", "pénurie", "gaspillage", "coûteux", "pas accès", "sans accès")
# A non-digital local business (workshop, shop): its whole national market is small.
SMALL_LOCAL_TAM = 5e6
SMALL_LOCAL_COMPETITORS = 6
SMALL_LOCAL_COMPETITOR_TYPES = "artisans et commerces de proximité, offres informelles, grandes enseignes de la région"


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _round_sig(value: float) -> float:
    """Round to 2 significant digits (orders of magnitude, not false precision)."""
    if value <= 0:
        return 0.0
    digits = len(str(int(value))) - 2
    step = 10 ** max(digits, 0)
    return float(round(value / step) * step)


def detect_sector(brief: ProjectBrief) -> Sector:
    """The declared sector always wins: a known one gets its sizing profile, an unknown one keeps its own
    name with the generic profile. The description is only used when no sector is declared."""
    declared = brief.sector.strip()
    if declared:
        known = next((s for s in SECTORS if s.pattern.search(declared)), None)
        if known is not None:
            return known
        return replace(DEFAULT_SECTOR, label=declared)
    text = f"{brief.title} {brief.description}"
    return next((s for s in SECTORS if s.pattern.search(text)), DEFAULT_SECTOR)


def detect_breadth(brief: ProjectBrief) -> tuple[str, tuple[float, float]]:
    for label, pattern, share in BREADTH:
        if pattern.search(brief.target_market):
            return label, share
    return "non précisée", (0.10, 0.25)


def analyze(brief: ProjectBrief) -> AgentOutput:
    rng = seed_from(brief)
    cur = brief.currency
    sector = detect_sector(brief)
    if is_small_local(brief):
        sector = replace(sector, tam=SMALL_LOCAL_TAM, competitors=SMALL_LOCAL_COMPETITORS,
                         competitor_types=SMALL_LOCAL_COMPETITOR_TYPES)
    breadth, (share_lo, share_hi) = detect_breadth(brief)

    tam = _round_sig(sector.tam * rng.uniform(0.6, 1.5))
    sam = _round_sig(tam * rng.uniform(share_lo, share_hi))
    # Reachable share grows with the means available, within 0.5 %-10 % of the SAM.
    som = _round_sig(_clamp(max(brief.budget, 10_000) * rng.uniform(1.5, 4.0), sam * 0.005, sam * 0.10))
    competitors = int(_clamp(sector.competitors + rng.randint(-3, 6), 2, 25))

    need_signals = len(NEED.findall(f"{brief.description} {brief.assumptions or ''}"))
    demand = 3 + (1 if sector.hot else 0) + (1 if need_signals else 0) - (1 if competitors > 15 else 0)
    demand = int(_clamp(demand, 1, 5))

    score = 50 + (demand - 3) * 10 - (competitors - 8) * 1.2 + (5 if breadth in ("nationale", "internationale") else 0)
    score = int(_clamp(round(score + rng.uniform(-4, 4)), 10, 95))

    findings = [
        Finding(
            title="Segments de clientèle",
            detail=(
                f"Cible principale : {brief.target_market or 'non précisée'} (portée {breadth}), "
                f"dans le secteur {sector.label}. Intensité du besoin estimée à {demand}/5."
            ),
            severity=Severity.LOW if demand >= 4 else Severity.MEDIUM,
        ),
        Finding(
            title="Hypothèses de dimensionnement du marché",
            detail=(
                f"Ordre de grandeur heuristique : TAM ≈ {format_amount(tam, cur)} pour le secteur {sector.label}, "
                f"SAM ≈ {format_amount(sam, cur)} ({sam / tam * 100:.0f} % du TAM pour une cible {breadth}), "
                f"SOM ≈ {format_amount(som, cur)} atteignable avec le budget déclaré. À valider par une étude terrain."
            ),
            severity=Severity.LOW,  # an assumption statement, not a risk
        ),
        Finding(
            title="Concurrence " + ("forte" if competitors > 15 else "modérée" if competitors > 8 else "limitée"),
            detail=f"Environ {competitors} concurrents directs ; catégories principales : {sector.competitor_types}.",
            severity=Severity.HIGH if competitors > 15 else Severity.MEDIUM if competitors > 8 else Severity.LOW,
        ),
    ]
    if competitors > 10:
        findings.append(Finding(
            title="Différenciation à démontrer",
            detail=f"Sur un marché comptant une dizaine d'acteurs ou plus, « {brief.title} » doit prouver un avantage net (prix, service ou spécialisation).",
            severity=Severity.MEDIUM,
        ))
    if not need_signals:
        findings.append(Finding(
            title="Besoin client peu documenté",
            detail="La description ne précise pas le problème client à résoudre ; l'intensité du besoin reste une hypothèse.",
            severity=Severity.MEDIUM,
        ))

    recommendations = [
        f"Mener 15 à 20 entretiens avec des clients de la cible « {brief.target_market or 'visée'} » pour valider le besoin et la disposition à payer.",
        "Lancer une expérience de validation (page d'inscription ou pilote avec 5 à 10 clients) avant d'élargir l'offre.",
        "Tester deux niveaux de prix et suivre le taux de conversion par canal d'acquisition.",
        "Prioriser un ou deux canaux d'acquisition (partenariats sectoriels, vente directe, réseaux sociaux ciblés).",
    ]
    if competitors > 10:
        recommendations.append("Formuler une proposition de valeur différenciante sur un segment de niche avant d'attaquer le marché large.")

    summary = (
        f"Le marché de « {brief.title} » ({sector.label}) est estimé à environ {format_amount(tam, cur)} (TAM), "
        f"dont {format_amount(sam, cur)} adressables pour une cible {breadth} et {format_amount(som, cur)} "
        f"réalistement captables dans l'horizon du projet. "
        f"Le besoin est évalué à {demand}/5 face à environ {competitors} concurrents directs. "
        + ("Le marché paraît ouvert." if score >= 60 else "Le positionnement doit être affiné.")
    )

    return AgentOutput(
        score=score,
        summary=summary,
        findings=findings,
        recommendations=recommendations,
        metrics=[
            Metric(name="tam", value=tam, unit=cur),
            Metric(name="sam", value=sam, unit=cur),
            Metric(name="som", value=som, unit=cur),
            Metric(name="competitors_count", value=float(competitors), unit="count"),
            Metric(name="demand_level", value=float(demand), unit="1-5"),
        ],
        confidence=round(rng.uniform(0.4, 0.55), 2),
    )
