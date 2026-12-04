"""Shared mock-mode heuristics, so the four agents describe the same project consistently (CT-06 calibration).

- `typical_need(brief)`: order of magnitude of the money a project of this kind needs to launch
  (sector, scale, advanced technologies). Financial (investment), technical and risk (funding) all use it,
  instead of scaling everything to the declared budget.
- `is_digital(brief)`: is the product software at all? A neighbourhood workshop is not.
- `is_small_local(brief)`: a non-digital project aimed at a local market (small TAM, small needs).
- `deep_tech(brief)`: advanced technologies mentioned (IA, blockchain, IoT).
"""

from __future__ import annotations

import re

from .models import ProjectBrief


def rx(*words: str) -> re.Pattern[str]:
    """Whole-word, case-insensitive alternation (accents are handled by Python's Unicode \\b)."""
    return re.compile(r"\b(?:" + "|".join(words) + r")\b", re.IGNORECASE)


FINTECH = rx("fintech", "banque", "bancaire", "crédit", "microcrédit", "assurance", "wallet",
             "portefeuille électronique", "néobanque", "transfert d'argent")
HEALTH = rx("santé", "healthtech", "medtech", "médical", "médicale", "médicales", "clinique", "patients?")
COMMERCE = rx("e-commerce", "boutique en ligne", "vente en ligne", "livraison", "logistique", "transport")
AGRI = rx("agritech", "agricole", "agriculture", "agriculteurs?", "fermes?", "irrigation")

DEEP_TECH = {
    "intelligence artificielle": rx("ia", "ai", "intelligence artificielle", "machine learning", "deep learning",
                                    "apprentissage automatique", "llm"),
    "blockchain": rx("blockchain", "crypto", "nft", "smart contracts?", "web3"),
    "objets connectés": rx("iot", "capteurs?", "objets connectés", "connectés?"),
}

DIGITAL = rx("application", "applications", "app", "plateforme", "site", "en ligne", "logiciel", "numérique",
             "digital", "digitale", "web", "mobile", "saas", "marketplace", "api", "ia", "ai",
             "intelligence artificielle", "blockchain", "iot", "e-commerce")
LOCAL = rx("quartier", "ville", "tunis", "grand tunis", "sfax", "sousse", "bizerte", "nabeul", "région",
           "régional", "régionale", "gouvernorat", "local", "locale", "locaux")

# Typical launch needs by kind of project (project currency), checked in this order.
SECTOR_NEEDS: tuple[tuple[re.Pattern[str], float], ...] = (
    (FINTECH, 150_000.0),
    (HEALTH, 120_000.0),
    (COMMERCE, 60_000.0),
    (AGRI, 50_000.0),
)
DEFAULT_NEED = 40_000.0
SMALL_LOCAL_NEED = 15_000.0
DEEP_TECH_FACTOR = 1.4  # per advanced technology


def project_text(brief: ProjectBrief) -> str:
    """What the project *is* (not who it sells to)."""
    return " ".join([brief.title, brief.description, brief.sector, brief.assumptions or ""])


def is_digital(brief: ProjectBrief) -> bool:
    return bool(DIGITAL.search(project_text(brief)))


def deep_tech(brief: ProjectBrief) -> list[str]:
    text = project_text(brief)
    return [label for label, pattern in DEEP_TECH.items() if pattern.search(text)]


def is_small_local(brief: ProjectBrief) -> bool:
    return not is_digital(brief) and bool(LOCAL.search(f"{brief.target_market} {brief.description}"))


def typical_need(brief: ProjectBrief) -> float:
    text = project_text(brief)
    need = next((amount for pattern, amount in SECTOR_NEEDS if pattern.search(text)), DEFAULT_NEED)
    if is_small_local(brief):
        need = min(need, SMALL_LOCAL_NEED)
    return need * DEEP_TECH_FACTOR ** len(deep_tech(brief))
