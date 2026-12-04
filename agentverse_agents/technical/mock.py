"""Deterministic technical heuristics (mock mode): complexity from keywords, budget and horizon."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..common.base import format_amount, seed_from
from ..common.heuristics import is_digital
from ..common.models import AgentOutput, Finding, Metric, ProjectBrief, Severity

BASE_COMPLEXITY = 1.5
MONTHLY_COST_PER_PERSON = 2_500.0  # rough loaded cost per team member, in project currency


@dataclass(frozen=True)
class Feature:
    label: str
    pattern: re.Pattern[str]
    weight: float
    stack: str
    risk: str
    maturity_penalty: float = 3.0  # tech_readiness points lost; mature tech costs little


def _rx(*words: str) -> re.Pattern[str]:
    return re.compile(r"\b(?:" + "|".join(words) + r")\b", re.IGNORECASE)


FEATURES: tuple[Feature, ...] = (
    Feature("intelligence artificielle", _rx("ia", "ai", "intelligence artificielle", "machine learning",
                                             "apprentissage automatique", "deep learning", "llm", "chatbot"),
            1.0, "service d'IA (API de modèle de langage ou scikit-learn selon le besoin)",
            "Maturité et qualité des données d'entraînement ou d'évaluation des briques d'IA à démontrer.", 15.0),
    Feature("blockchain", _rx("blockchain", "crypto", "nft", "smart contracts?", "web3"),
            1.5, "blockchain (réseau public de niveau 2 ou registre permissionné)",
            "Technologie blockchain coûteuse à sécuriser et à auditer, avec un cadre réglementaire incertain.", 25.0),
    Feature("application mobile", _rx("mobile", "android", "ios", "smartphone"),
            0.5, "application mobile multiplateforme (React Native ou Flutter)",
            "Publication et maintenance sur deux magasins d'applications (Android et iOS)."),
    Feature("place de marché", _rx("marketplace", "place de marché", "mise en relation", "relie", "relier"),
            0.5, "gestion multi-acteurs (comptes, catalogue, commandes)",
            "Équilibre offre / demande à amorcer et logique multi-acteurs à sécuriser."),
    Feature("objets connectés", _rx("iot", "capteurs?", "objets connectés", "connecté", "connectés"),
            1.0, "collecte IoT (MQTT, passerelle et base de séries temporelles)",
            "Matériel à sourcer, fiabilité terrain des capteurs et connectivité intermittente.", 12.0),
    Feature("paiement en ligne", _rx("paiement", "payment", "wallet", "portefeuille électronique"),
            0.5, "intégration d'une passerelle de paiement agréée",
            "Conformité des paiements (agrément, sécurité des transactions, rapprochement comptable)."),
    Feature("temps réel / géolocalisation", _rx("temps réel", "géolocalisation", "gps", "livraison", "tracking"),
            0.5, "suivi temps réel (WebSockets et cartographie)",
            "Fiabilité du suivi temps réel et coûts des services de cartographie à la montée en charge."),
    Feature("données sensibles", _rx("santé", "médical", "médicale", "patients?", "biométrique"),
            0.5, "hébergement conforme pour données sensibles",
            "Protection des données personnelles sensibles (consentement, chiffrement, hébergement agréé)."),
)

BASE_STACK = "front-end React + TypeScript, back-end FastAPI (Python), base PostgreSQL, hébergement cloud managé"


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def detect_features(brief: ProjectBrief) -> list[Feature]:
    text = " ".join([brief.title, brief.description, brief.sector, brief.assumptions or ""])
    return [f for f in FEATURES if f.pattern.search(text)]


NON_DIGITAL_STACK = (
    "outils SaaS existants plutôt qu'un développement sur mesure : site vitrine ou page professionnelle, "
    "prise de rendez-vous en ligne, logiciel de caisse et de facturation, tableur de suivi des stocks"
)


def analyze_non_digital(brief: ProjectBrief, rng) -> AgentOutput:
    """The product is not software (e.g. a workshop or a shop): only light, off-the-shelf tooling is needed."""
    cur = brief.currency
    horizon = max(1, brief.horizon_months)
    team_size = 2 + rng.randint(0, 1)
    setup_months = 2 + rng.randint(0, 1)
    tooling_cost = 150.0 * 12  # off-the-shelf subscriptions, first year (heuristic)
    beyond_horizon = setup_months > horizon
    score = int(_clamp(round(86 - (12 if beyond_horizon else 0) + rng.uniform(-3, 3)), 10, 95))
    findings = [
        Finding(
            title="Complexité technique faible",
            detail=(
                f"« {brief.title} » n'est pas un produit logiciel : les besoins techniques se limitent à des outils "
                "de gestion courants (rendez-vous, caisse, stocks, présence en ligne). Complexité estimée à 1/5."
            ),
            severity=Severity.LOW,
        ),
        Finding(title="Stack recommandée", detail=NON_DIGITAL_STACK[0].upper() + NON_DIGITAL_STACK[1:] + ".",
                severity=Severity.LOW),
        Finding(
            title="Mise en place " + ("supérieure à l'horizon du projet" if beyond_horizon else "rapide"),
            detail=(
                f"Hypothèse : {setup_months} mois pour équiper l'activité avec une équipe de {team_size} personnes, "
                f"et environ {format_amount(tooling_cost, cur)} d'abonnements la première année."
            ),
            severity=Severity.MEDIUM if beyond_horizon else Severity.LOW,
        ),
    ]
    recommendations = [
        "Choisir des outils SaaS standards (prise de rendez-vous, caisse, facturation) plutôt qu'un développement spécifique.",
        "Créer une fiche d'établissement et une page simple pour être trouvé par les clients de la zone.",
        "Former l'équipe aux outils choisis et sauvegarder régulièrement les données clients et comptables.",
    ]
    summary = (
        f"« {brief.title} » est un projet peu numérique : sa faisabilité technique repose sur des outils du marché "
        f"plutôt que sur un développement logiciel. La mise en place prendrait environ {setup_months} mois avec "
        f"{team_size} personnes, avec des technologies matures (95 %)."
    )
    return AgentOutput(
        score=score,
        summary=summary,
        findings=findings,
        recommendations=recommendations,
        metrics=[
            Metric(name="complexity", value=1.0, unit="1-5"),
            Metric(name="team_size", value=float(team_size), unit="people"),
            Metric(name="mvp_duration", value=float(setup_months), unit="months"),
            Metric(name="tech_readiness", value=95.0, unit="%"),
        ],
        confidence=round(rng.uniform(0.5, 0.65), 2),
    )


def analyze(brief: ProjectBrief) -> AgentOutput:
    rng = seed_from(brief)
    if not is_digital(brief):
        return analyze_non_digital(brief, rng)
    cur = brief.currency
    horizon = max(1, brief.horizon_months)
    features = detect_features(brief)

    raw = BASE_COMPLEXITY + sum(f.weight for f in features) + rng.uniform(-0.3, 0.3)
    complexity = int(_clamp(round(raw), 1, 5))
    team_size = int(_clamp(round(2 + (complexity - 1) * 1.5 + rng.randint(0, 2)), 2, 12))
    mvp_duration = int(_clamp(round(1 + complexity * 2 + rng.uniform(-1, 1.5)), 2, 18))
    penalty = sum(f.maturity_penalty for f in features)
    tech_readiness = int(_clamp(round(95 - penalty + rng.uniform(-4, 2)), 20, 95))

    mvp_cost = team_size * mvp_duration * MONTHLY_COST_PER_PERSON
    budget_short = brief.budget < mvp_cost
    beyond_horizon = mvp_duration > horizon

    score = 92 - (complexity - 1) * 10
    if beyond_horizon:
        score -= 12
    if budget_short:
        score -= 10
    score = int(_clamp(round(score + rng.uniform(-3, 3)), 10, 95))

    components = ["back-end et API", "base de données", "interface web"] + [f.label for f in features]
    findings = [
        Finding(
            title=f"Complexité technique {'élevée' if complexity >= 4 else 'modérée' if complexity == 3 else 'limitée'}",
            detail=(
                f"Composants principaux identifiés pour « {brief.title} » : {', '.join(components)}. "
                f"Complexité globale estimée à {complexity}/5."
            ),
            severity=Severity.HIGH if complexity >= 4 else Severity.MEDIUM if complexity == 3 else Severity.LOW,
        ),
        Finding(
            title="Stack recommandée",
            detail=BASE_STACK + "".join(f" ; {f.stack}" for f in features) + ".",
            severity=Severity.LOW,
        ),
        Finding(
            title="Durée du MVP " + ("supérieure à l'horizon du projet" if beyond_horizon else "compatible avec l'horizon"),
            detail=(
                f"MVP estimé à {mvp_duration} mois avec une équipe de {team_size} personnes, "
                f"pour un horizon de {horizon} mois (hypothèse heuristique à affiner)."
            ),
            severity=Severity.HIGH if beyond_horizon else Severity.LOW,
        ),
    ]
    if budget_short:
        findings.append(Finding(
            title="Budget insuffisant pour l'équipe du MVP",
            detail=(
                f"Hypothèse de {format_amount(MONTHLY_COST_PER_PERSON, cur)} par personne et par mois : le MVP coûterait "
                f"environ {format_amount(mvp_cost, cur)}, au-delà du budget déclaré ({format_amount(brief.budget, cur)})."
            ),
            severity=Severity.HIGH if brief.budget < 0.6 * mvp_cost else Severity.MEDIUM,
        ))
    for feature in features[:2]:
        findings.append(Finding(title=f"Risque technique : {feature.label}", detail=feature.risk, severity=Severity.MEDIUM))
    findings = findings[:6]

    recommendations = [
        "Limiter le MVP aux parcours essentiels et reporter les fonctionnalités secondaires après les premiers retours clients.",
        "Mettre en place dès le départ l'intégration continue, les tests automatisés et la sauvegarde des données.",
        f"Constituer un noyau de {min(team_size, 3)} développeurs polyvalents et compléter par des prestataires ciblés.",
    ]
    if any(f.label in ("intelligence artificielle", "blockchain", "objets connectés") for f in features):
        recommendations.append("Réaliser une preuve de concept de 4 à 6 semaines sur la brique la plus risquée avant d'engager le développement complet.")
    if beyond_horizon or budget_short:
        recommendations.append("Réduire le périmètre ou étaler le développement en lots pour tenir l'horizon et le budget.")
    recommendations = recommendations[:5]

    summary = (
        f"« {brief.title} » présente une complexité technique estimée à {complexity}/5"
        + (f", liée notamment à : {', '.join(f.label for f in features)}" if features else "")
        + f". Un MVP nécessiterait environ {mvp_duration} mois avec une équipe de {team_size} personnes. "
        f"La maturité des technologies nécessaires est estimée à {tech_readiness} %. "
        + ("Le calendrier ou le budget doivent être ajustés." if beyond_horizon or budget_short
           else "Le projet paraît réalisable dans l'horizon et le budget prévus.")
    )

    return AgentOutput(
        score=score,
        summary=summary,
        findings=findings,
        recommendations=recommendations,
        metrics=[
            Metric(name="complexity", value=float(complexity), unit="1-5"),
            Metric(name="team_size", value=float(team_size), unit="people"),
            Metric(name="mvp_duration", value=float(mvp_duration), unit="months"),
            Metric(name="tech_readiness", value=float(tech_readiness), unit="%"),
        ],
        confidence=round(rng.uniform(0.45, 0.6), 2),
    )
