"""Deterministic risk heuristics (mock mode): a catalogue weighted by sector, budget and horizon."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..common.base import format_amount, seed_from
from ..common.heuristics import is_digital, typical_need
from ..common.models import AgentOutput, Finding, Metric, ProjectBrief, Severity


def _rx(*words: str) -> re.Pattern[str]:
    return re.compile(r"\b(?:" + "|".join(words) + r")\b", re.IGNORECASE)


# Financial-service products (licensing needed); merely taking payments in an app is PAYMENT.
FINTECH = _rx("fintech", "banque", "bancaire", "crédit", "microcrédit", "assurance", "wallet",
              "portefeuille électronique", "néobanque", "transfert d'argent")
PAYMENT = _rx("paiement", "paiements", "payment")
HEALTH = _rx("santé", "medtech", "médical", "médicale", "clinique", "patients?")
AGRI = _rx("agritech", "agricole", "agriculture", "agriculteurs?", "récoltes?")
TOURISM = _rx("tourisme", "touristique", "hôtels?", "voyages?")
DELIVERY = _rx("livraison", "logistique", "e-commerce", "commerce", "transport")
DEEP_TECH = _rx("ia", "ai", "intelligence artificielle", "machine learning", "blockchain", "iot", "capteurs?")
PLATFORM = _rx("mobile", "android", "ios", "application", "paiement", "cloud", "api")
PERSONAL_DATA = _rx("clients?", "utilisateurs?", "patients?", "comptes?", "données", "paiement", "inscription")


LIKELIHOOD_IMPACT = {
    Severity.HIGH: "Probabilité élevée, impact élevé",
    Severity.MEDIUM: "Probabilité moyenne, impact modéré",
    Severity.LOW: "Probabilité faible, impact limité",
}
ORDER = {Severity.HIGH: 0, Severity.MEDIUM: 1, Severity.LOW: 2}


@dataclass(frozen=True)
class Risk:
    title: str
    detail: str
    severity: Severity
    mitigation: str


def identify_risks(brief: ProjectBrief, rng) -> list[Risk]:
    text = " ".join([brief.title, brief.description, brief.sector, brief.target_market, brief.assumptions or ""])
    cur = brief.currency
    need = typical_need(brief)  # shared with the financial agent (common/heuristics.py)
    digital = is_digital(brief)
    ratio = brief.budget / need
    risks: list[Risk] = []

    # Financial
    sev = Severity.HIGH if ratio < 0.6 else Severity.MEDIUM if ratio < 1.2 else Severity.LOW
    risks.append(Risk(
        "Trésorerie insuffisante avant la rentabilité",
        f"Le budget déclaré ({format_amount(brief.budget, cur)}) est à comparer à un besoin typique d'environ "
        f"{format_amount(need, cur)} pour ce type de projet (hypothèse heuristique).",
        sev,
        "Établir un plan de trésorerie mensuel, sécuriser un financement complémentaire et définir des jalons de dépenses.",
    ))
    # Market
    risks.append(Risk(
        "Adoption plus lente que prévu",
        f"Les clients de la cible « {brief.target_market or 'visée'} » peuvent tarder à changer leurs habitudes, "
        "ce qui retarde le chiffre d'affaires.",
        Severity.MEDIUM,
        "Valider la demande par un pilote avec quelques clients engagés avant le lancement à grande échelle.",
    ))
    # Technical
    deep = bool(DEEP_TECH.search(text))
    risks.append(Risk(
        "Dépendance à des compétences techniques rares",
        "Le produit repose sur des technologies avancées dont les profils sont rares et coûteux."
        if deep else "Le développement dépend d'un petit nombre de développeurs clés."
        if digital else "L'activité repose sur le savoir-faire de quelques personnes clés, difficiles à remplacer.",
        Severity.HIGH if deep and ratio < 1.0 else Severity.MEDIUM if deep else Severity.LOW,
        "Documenter l'architecture, éviter les profils uniques et s'appuyer sur des briques techniques éprouvées.",
    ))
    # Legal / data protection
    sensitive = bool(HEALTH.search(text) or FINTECH.search(text))
    if sensitive or PERSONAL_DATA.search(text):
        risks.append(Risk(
            "Protection des données personnelles",
            "Le projet traite des données personnelles"
            + (" sensibles (santé ou finances)" if sensitive else "")
            + " soumises à la législation nationale sur la protection des données (déclaration, consentement, sécurité).",
            Severity.HIGH if HEALTH.search(text) else Severity.MEDIUM if sensitive else Severity.LOW,
            "Réaliser une analyse de conformité, recueillir le consentement et chiffrer les données sensibles.",
        ))
    # Sector-specific regulatory / operational
    if FINTECH.search(text):
        risks.append(Risk(
            "Agrément réglementaire des services financiers",
            "Les services de paiement ou de crédit exigent un agrément ou un partenariat avec un établissement agréé ; "
            "l'absence d'agrément peut bloquer le lancement.",
            Severity.HIGH,
            "Engager tôt les démarches d'agrément ou s'adosser à un partenaire bancaire agréé.",
        ))
    if HEALTH.search(text):
        risks.append(Risk(
            "Cadre réglementaire du secteur de la santé",
            "Les solutions de santé sont soumises à des autorisations et à une validation par les professionnels.",
            Severity.MEDIUM,
            "Associer des professionnels de santé dès la conception et vérifier les autorisations nécessaires.",
        ))
    if AGRI.search(text):
        risks.append(Risk(
            "Saisonnalité et aléas climatiques",
            "Les volumes agricoles varient selon les saisons et les conditions climatiques, ce qui rend l'activité irrégulière.",
            Severity.MEDIUM,
            "Diversifier les produits et les fournisseurs et prévoir des stocks ou des contrats saisonniers.",
        ))
    # Tourism is judged on what the project is, not on who it sells to (hotels can be clients).
    if TOURISM.search(f"{brief.sector} {brief.title} {brief.description}"):
        risks.append(Risk(
            "Saisonnalité de la demande touristique",
            "La demande se concentre sur quelques mois et dépend du contexte international.",
            Severity.MEDIUM,
            "Développer une clientèle hors saison et des offres pour le marché local.",
        ))
    if DELIVERY.search(text):
        risks.append(Risk(
            "Logistique du dernier kilomètre",
            "Les coûts et délais de livraison peuvent dégrader la marge et la satisfaction client.",
            Severity.MEDIUM,
            "Tester des partenariats logistiques et regrouper les livraisons par zone.",
        ))
    # Operational / team
    risks.append(Risk(
        "Dépendance aux fondateurs",
        "Une équipe réduite concentre les décisions et les savoir-faire sur quelques personnes.",
        Severity.MEDIUM if rng.random() < 0.4 else Severity.LOW,
        "Formaliser les rôles, documenter les processus et prévoir un plan de recrutement.",
    ))
    # Supplier / platform dependency
    if digital:
        risks.append(Risk(
            "Dépendance à des plateformes tierces",
            "Le service s'appuie sur des fournisseurs externes (hébergement cloud, magasins d'applications, passerelles) "
            "dont les conditions peuvent changer.",
            Severity.MEDIUM if PLATFORM.search(text) and (FINTECH.search(text) or PAYMENT.search(text)) else Severity.LOW,
            "Prévoir des solutions de repli et éviter l'enfermement chez un fournisseur unique.",
        ))
    else:
        risks.append(Risk(
            "Dépendance aux fournisseurs",
            "L'approvisionnement (pièces, matières, consommables) dépend de quelques fournisseurs dont les prix "
            "et les délais peuvent varier.",
            Severity.LOW,
            "Identifier au moins deux fournisseurs par poste clé et garder un petit stock de sécurité.",
        ))
    # Schedule
    if brief.horizon_months < 6:
        risks.append(Risk(
            "Calendrier trop serré",
            f"Un horizon de {brief.horizon_months} mois laisse peu de marge pour développer, tester et lancer.",
            Severity.HIGH if brief.horizon_months < 3 else Severity.MEDIUM,
            "Revoir le calendrier ou réduire le périmètre du lancement.",
        ))

    risks.sort(key=lambda r: ORDER[r.severity])  # stable: catalogue order within a severity
    return risks[:8]


def analyze(brief: ProjectBrief) -> AgentOutput:
    rng = seed_from(brief)
    risks = identify_risks(brief, rng)
    high = sum(r.severity is Severity.HIGH for r in risks)
    medium = sum(r.severity is Severity.MEDIUM for r in risks)
    low = sum(r.severity is Severity.LOW for r in risks)

    score = int(max(10, min(95, round(92 - 15 * high - 6 * medium - 1 * low + rng.uniform(-3, 3)))))
    residual = int(max(1, min(5, round((95 - score) / 18) + 1)))

    findings = [
        Finding(title=r.title, detail=f"{LIKELIHOOD_IMPACT[r.severity]}. {r.detail}", severity=r.severity)
        for r in risks
    ]
    recommendations = [r.mitigation for r in risks if r.severity is not Severity.LOW]
    for r in risks:  # at least 3 measures, completed with LOW-risk mitigations
        if len(recommendations) >= 3:
            break
        if r.mitigation not in recommendations:
            recommendations.append(r.mitigation)

    summary = (
        f"L'analyse de « {brief.title} » identifie {len(risks)} risques principaux : "
        f"{high} élevé(s), {medium} moyen(s) et {low} faible(s). "
        + (f"Le risque le plus critique est « {risks[0].title.lower()} ». " if high else "")
        + f"Après les mesures d'atténuation proposées, le risque résiduel est estimé à {residual}/5. "
        + ("Les risques paraissent maîtrisables." if score >= 75
           else "Les risques sont significatifs mais atténuables." if score >= 50
           else "Plusieurs risques critiques doivent être traités avant le lancement.")
    )

    return AgentOutput(
        score=score,
        summary=summary,
        findings=findings,
        recommendations=recommendations[:8],
        metrics=[
            Metric(name="high_risks", value=float(high), unit="count"),
            Metric(name="medium_risks", value=float(medium), unit="count"),
            Metric(name="low_risks", value=float(low), unit="count"),
            Metric(name="residual_risk", value=float(residual), unit="1-5"),
        ],
        confidence=round(rng.uniform(0.45, 0.6), 2),
    )
