"""Fake agent results and synthesis for the mock orchestrator.

Results are plausible French text with the mandatory metrics of ARCHITECTURE §5.3, and they vary
deterministically with the brief (seeded by title + budget). The synthesis follows the §6 rules
exactly, so the UI and the Projects Service see what the real orchestrator will produce.
"""

import hashlib
import random
from typing import Any

AGENTS: tuple[str, ...] = ("financial", "technical", "market", "risk")
BASE_WEIGHTS: dict[str, float] = {"financial": 0.30, "technical": 0.25, "market": 0.25, "risk": 0.20}
MIN_AGENTS_OK = 3
VERDICT_LABELS = {
    "GO": "Favorable",
    "GO_WITH_CONDITIONS": "Favorable sous conditions",
    "NO_GO": "Défavorable",
}
AGENT_LABELS = {"financial": "financier", "technical": "technique", "market": "marché", "risk": "risques"}
SEVERITY_RANK = {"HIGH": 0, "MEDIUM": 1}


# --------------------------------------------------------------------------- helpers

def _seed(brief: dict, salt: str) -> int:
    key = f"{brief.get('title', '')}|{float(brief.get('budget') or 0):.2f}|{salt}"
    return int.from_bytes(hashlib.sha256(key.encode("utf-8")).digest()[:8], "big")


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _money(value: float) -> str:
    return f"{value:,.0f}".replace(",", " ")


def _severity(score: int, rng: random.Random) -> str:
    r = rng.random()
    if score < 50:
        return "HIGH" if r < 0.5 else "MEDIUM" if r < 0.85 else "LOW"
    if score < 70:
        return "HIGH" if r < 0.2 else "MEDIUM" if r < 0.7 else "LOW"
    return "HIGH" if r < 0.05 else "MEDIUM" if r < 0.4 else "LOW"


def _qualifier(score: int, feminine: bool = True) -> str:
    if score >= 70:
        return "solide"
    if score >= 50:
        return "correcte" if feminine else "correct"
    return "fragile"


def _findings(pool: list[tuple[str, str]], count: int, score: int, rng: random.Random) -> list[dict]:
    return [
        {"title": title, "detail": detail, "severity": _severity(score, rng)}
        for title, detail in rng.sample(pool, k=min(count, len(pool)))
    ]


def agent_score(brief: dict, agent: str) -> int:
    """Project-level quality plus an agent-specific offset, both deterministic."""
    quality = random.Random(_seed(brief, "quality")).randint(35, 88)
    offset = random.Random(_seed(brief, agent)).randint(-15, 15)
    return int(_clamp(quality + offset, 5, 98))


# --------------------------------------------------------------------------- agents

def _financial(brief: dict, score: int, rng: random.Random) -> dict:
    cur, budget, s = brief["currency"], float(brief["budget"]), score / 100
    initial = round(budget * (0.55 + 0.35 * rng.random()), -2)
    monthly = round(budget * (0.02 + 0.05 * rng.random()), -1)
    revenue = round(monthly * 12 * (0.5 + 1.2 * s), -2)
    break_even = int(_clamp(round(36 - 28 * s + rng.uniform(-3, 3)), 3, 60))
    roi = round(-30 + 200 * s + rng.uniform(-10, 10), 1)
    runway = int(budget / monthly) if monthly else 0
    pool = [
        ("Besoin en fonds de roulement élevé",
         f"Les coûts d'exploitation mensuels estimés (≈ {_money(monthly)} {cur}) pèsent sur la trésorerie avant le point mort."),
        ("Point mort à confirmer",
         f"Le point mort est estimé à {break_even} mois, ce qui suppose une montée en charge commerciale rapide."),
        ("Dépendance à un financement externe",
         f"Le budget de {_money(budget)} {cur} couvre environ {runway} mois d'exploitation ; une levée complémentaire est probable."),
        ("Hypothèses de revenus ambitieuses",
         f"Un chiffre d'affaires de {_money(revenue)} {cur} dès la première année exige un taux de conversion élevé."),
        ("Structure de coûts maîtrisable",
         "Les charges sont majoritairement variables, ce qui limite l'exposition en cas de démarrage lent."),
    ]
    recommendations = rng.sample([
        "Construire un plan de trésorerie mensuel sur 24 mois avec un scénario pessimiste.",
        "Valider le prix de vente auprès d'au moins 20 clients pilotes avant le lancement.",
        "Prévoir une réserve de trésorerie couvrant 6 mois de charges fixes.",
        "Identifier les subventions et prêts d'honneur accessibles au secteur.",
        "Suivre mensuellement le coût d'acquisition client et la valeur vie client.",
    ], k=3)
    return {
        "score": score,
        "summary": (f"La viabilité financière du projet est jugée {_qualifier(score)} : point mort estimé à "
                    f"{break_even} mois et retour sur investissement à 3 ans d'environ {roi:.0f} %."),
        "findings": _findings(pool, 3, score, rng),
        "recommendations": recommendations,
        "metrics": [
            {"name": "initial_investment", "value": initial, "unit": cur},
            {"name": "monthly_operating_cost", "value": monthly, "unit": cur},
            {"name": "revenue_year1", "value": revenue, "unit": cur},
            {"name": "break_even_months", "value": break_even, "unit": "months"},
            {"name": "roi_3y", "value": roi, "unit": "%"},
        ],
    }


def _technical(brief: dict, score: int, rng: random.Random) -> dict:
    s = score / 100
    complexity = int(_clamp(round(5 - 4 * s + rng.uniform(-0.6, 0.6)), 1, 5))
    team = 2 + complexity + rng.randint(0, 3)
    mvp = int(_clamp(complexity * 2 + rng.randint(-1, 2), 1, 18))
    readiness = int(_clamp(round(40 + 55 * s + rng.uniform(-5, 5)), 0, 100))
    pool = [
        ("Intégrations tierces nombreuses",
         "Le produit dépend de plusieurs API externes (paiement, cartographie, messagerie) à fiabiliser."),
        ("Compétences rares à recruter",
         f"L'équipe cible de {team} personnes inclut des profils spécialisés difficiles à recruter localement."),
        ("Technologies éprouvées",
         f"La pile technique envisagée est mature (maturité estimée à {readiness} %), ce qui réduit le risque d'exécution."),
        ("Sécurité et protection des données",
         "Les données personnelles traitées imposent une conformité stricte (chiffrement, journalisation, consentement)."),
        ("Montée en charge à anticiper",
         "L'architecture doit supporter une croissance rapide du nombre d'utilisateurs sans refonte majeure."),
    ]
    recommendations = rng.sample([
        f"Limiter le MVP aux fonctionnalités essentielles pour le livrer en {mvp} mois.",
        "Choisir une architecture modulaire hébergée dans le cloud pour faciliter la montée en charge.",
        "Mettre en place l'intégration continue et des tests automatisés dès le premier sprint.",
        "Réaliser un prototype technique des intégrations les plus risquées avant le développement complet.",
        "Documenter une politique de sécurité et de sauvegarde des données dès la conception.",
    ], k=3)
    return {
        "score": score,
        "summary": (f"La faisabilité technique est {_qualifier(score)} : complexité {complexity}/5, MVP livrable en "
                    f"{mvp} mois avec une équipe de {team} personnes."),
        "findings": _findings(pool, 3, score, rng),
        "recommendations": recommendations,
        "metrics": [
            {"name": "complexity", "value": complexity, "unit": "1-5"},
            {"name": "team_size", "value": team, "unit": "people"},
            {"name": "mvp_duration", "value": mvp, "unit": "months"},
            {"name": "tech_readiness", "value": readiness, "unit": "%"},
        ],
    }


def _market(brief: dict, score: int, rng: random.Random) -> dict:
    cur, s = brief["currency"], score / 100
    tam = round(max(float(brief["budget"]), 10_000) * rng.uniform(80, 400), -3)
    sam = round(tam * rng.uniform(0.1, 0.3), -3)
    som = round(sam * (0.02 + 0.08 * s), -2)
    competitors = rng.randint(2, 25)
    demand = int(_clamp(round(1 + 4 * s + rng.uniform(-0.7, 0.7)), 1, 5))
    target = brief["target_market"]
    pool = [
        ("Concurrence établie",
         f"{competitors} concurrents directs ou indirects ont été identifiés sur le segment « {target} »."),
        ("Demande à valider",
         f"Le niveau de demande est estimé à {demand}/5 ; des entretiens clients sont nécessaires pour le confirmer."),
        ("Marché adressable significatif",
         f"Le marché adressable (SAM) est estimé à {_money(sam)} {cur}."),
        ("Coût d'acquisition client élevé",
         "Atteindre la cible demandera des investissements marketing soutenus pendant la phase de lancement."),
        ("Saisonnalité de la demande",
         f"Les achats du secteur {brief['sector']} varient fortement selon les périodes de l'année."),
    ]
    recommendations = rng.sample([
        f"Mener 30 entretiens qualitatifs avec des clients du segment « {target} ».",
        "Lancer une page d'attente pour mesurer l'intérêt avant le développement.",
        "Cartographier les concurrents et formaliser une proposition de valeur différenciante.",
        "Tester deux canaux d'acquisition avec un petit budget et comparer les coûts par client.",
        "Nouer un partenariat de distribution avec un acteur déjà présent sur le marché.",
    ], k=3)
    return {
        "score": score,
        "summary": (f"Le marché « {target} » présente une attractivité {_qualifier(score)} : {competitors} concurrents "
                    f"identifiés et une demande estimée à {demand}/5."),
        "findings": _findings(pool, 3, score, rng),
        "recommendations": recommendations,
        "metrics": [
            {"name": "tam", "value": tam, "unit": cur},
            {"name": "sam", "value": sam, "unit": cur},
            {"name": "som", "value": som, "unit": cur},
            {"name": "competitors_count", "value": competitors, "unit": "count"},
            {"name": "demand_level", "value": demand, "unit": "1-5"},
        ],
    }


def _risk(brief: dict, score: int, rng: random.Random) -> dict:
    pool = [
        ("Risque réglementaire",
         f"L'activité dans le secteur {brief['sector']} peut nécessiter des autorisations ou une conformité spécifique."),
        ("Risque de trésorerie",
         "Un retard de quelques mois sur les premières ventes pourrait épuiser la trésorerie disponible."),
        ("Dépendance à des personnes clés",
         "Le savoir-faire est concentré sur les fondateurs ; leur indisponibilité bloquerait le projet."),
        ("Risque d'exécution technique",
         "Des retards de développement repousseraient la mise sur le marché et la génération de revenus."),
        ("Risque concurrentiel",
         "Un acteur établi pourrait copier l'offre rapidement en s'appuyant sur sa base clients."),
        ("Risque de change et d'approvisionnement",
         f"Une partie des coûts pourrait être libellée dans une autre devise que le {brief['currency']}."),
    ]
    findings = _findings(pool, rng.randint(3, 5), score, rng)
    counts = {sev: sum(f["severity"] == sev for f in findings) for sev in ("HIGH", "MEDIUM", "LOW")}
    residual = int(_clamp(round(5 - score / 25), 1, 5))
    recommendations = rng.sample([
        "Faire valider le cadre juridique de l'activité par un conseil spécialisé.",
        "Constituer un plan de continuité documentant les savoir-faire clés.",
        "Négocier des délais de paiement fournisseurs alignés sur les encaissements clients.",
        "Découper le projet en jalons avec des critères d'arrêt ou de pivot explicites.",
        "Souscrire une assurance responsabilité civile professionnelle adaptée.",
        "Protéger la marque et les éléments différenciants (dépôt INNORPI, secret des affaires).",
    ], k=4)
    return {
        "score": score,
        "summary": (f"Le profil de risque est {_qualifier(score, feminine=False)} : {counts['HIGH']} risque(s) élevé(s), "
                    f"{counts['MEDIUM']} moyen(s) et {counts['LOW']} faible(s), pour un risque résiduel de {residual}/5."),
        "findings": findings,
        "recommendations": recommendations,
        "metrics": [
            {"name": "high_risks", "value": counts["HIGH"], "unit": "count"},
            {"name": "medium_risks", "value": counts["MEDIUM"], "unit": "count"},
            {"name": "low_risks", "value": counts["LOW"], "unit": "count"},
            {"name": "residual_risk", "value": residual, "unit": "1-5"},
        ],
    }


_BUILDERS = {"financial": _financial, "technical": _technical, "market": _market, "risk": _risk}


def pending_result(agent: str) -> dict[str, Any]:
    return {
        "agent": agent, "status": "PENDING", "score": None, "summary": None, "confidence": None,
        "findings": [], "recommendations": [], "metrics": [], "error": None, "duration_ms": None,
    }


def ok_result(agent: str, brief: dict, duration_ms: int) -> dict[str, Any]:
    """Complete, deterministic AgentResult for this brief."""
    rng = random.Random(_seed(brief, f"{agent}-content"))
    score = agent_score(brief, agent)
    content = _BUILDERS[agent](brief, score, rng)
    return {
        "agent": agent,
        "status": "OK",
        "confidence": round(rng.uniform(0.6, 0.9), 2),
        "error": None,
        "duration_ms": duration_ms,
        **content,
    }


# --------------------------------------------------------------------------- synthesis (§6)

def verdict_for(score: int, risk_high_findings: int) -> str:
    if score >= 70:
        verdict = "GO"
    elif score >= 50:
        verdict = "GO_WITH_CONDITIONS"
    else:
        verdict = "NO_GO"
    if verdict == "GO" and risk_high_findings >= 2:
        verdict = "GO_WITH_CONDITIONS"
    return verdict


def _dedupe(values: list[str], limit: int) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        key = value.strip().casefold()
        if key and key not in seen:
            seen.add(key)
            out.append(value)
        if len(out) == limit:
            break
    return out


def compute_synthesis(agents: dict[str, dict], brief: dict, min_ok: int = MIN_AGENTS_OK) -> dict | None:
    """Synthesis per ARCHITECTURE §6, or None when fewer than `min_ok` agents are OK (→ FAILED)."""
    ok = [name for name in AGENTS if agents.get(name, {}).get("status") == "OK"]
    if len(ok) < min_ok:
        return None
    missing = [name for name in AGENTS if name not in ok]

    total_weight = sum(BASE_WEIGHTS[name] for name in ok)
    weights = {name: BASE_WEIGHTS[name] / total_weight for name in ok}
    overall = int(round(sum(weights[name] * agents[name]["score"] for name in ok)))

    risk_high = sum(f["severity"] == "HIGH" for f in agents["risk"]["findings"]) if "risk" in ok else 0
    verdict = verdict_for(overall, risk_high)

    # key_risks: HIGH then MEDIUM, risk agent first on ties, then the §6 agent order.
    order = ["risk"] + [name for name in AGENTS if name != "risk"]
    candidates = [
        (SEVERITY_RANK[f["severity"]], order.index(name), i, f["title"])
        for name in ok
        for i, f in enumerate(agents[name]["findings"])
        if f["severity"] in SEVERITY_RANK
    ]
    key_risks = _dedupe([title for *_, title in sorted(candidates)], 5)
    next_steps = _dedupe([rec for name in order if name in ok for rec in agents[name]["recommendations"]], 6)

    return {
        "overall_score": overall,
        "verdict": verdict,
        "executive_summary": executive_summary(brief, agents, ok, missing, overall, verdict, key_risks, next_steps),
        "key_risks": key_risks,
        "next_steps": next_steps,
        "missing_agents": missing,
        "weights_used": {name: round(weights[name], 4) for name in ok},
    }


def executive_summary(brief, agents, ok, missing, overall, verdict, key_risks, next_steps) -> str:
    """Template fallback (mock mode): 4-6 French sentences."""
    best = max(ok, key=lambda name: agents[name]["score"])
    worst = min(ok, key=lambda name: agents[name]["score"])
    sentences = [
        f"Le projet « {brief['title']} » ({brief['sector']}, cible : {brief['target_market']}) obtient un score "
        f"global de {overall}/100, soit un avis « {VERDICT_LABELS[verdict]} ».",
        f"Le volet le plus solide est le volet {AGENT_LABELS[best]} ({agents[best]['score']}/100), tandis que le "
        f"volet {AGENT_LABELS[worst]} ({agents[worst]['score']}/100) appelle le plus de vigilance.",
        f"L'analyse porte sur un budget de {_money(float(brief['budget']))} {brief['currency']} et un horizon de "
        f"{brief['horizon_months']} mois.",
        (f"Le principal risque identifié est : {key_risks[0].lower()}." if key_risks
         else "Aucun risque majeur n'a été identifié par les agents."),
    ]
    if next_steps:
        sentences.append(f"Première action recommandée : {next_steps[0][0].lower()}{next_steps[0][1:]}")
    if missing:
        sentences.append(
            "Analyse partielle : le ou les volets " + ", ".join(AGENT_LABELS[m] for m in missing)
            + " n'ont pas pu être évalués."
        )
    return " ".join(sentences)
