"""French labels and value formatting for the PDF report."""

import re
from datetime import datetime
from xml.sax.saxutils import escape

NNBSP = " "  # narrow no-break space (thousands separator, French typography)
NBSP = " "   # no-break space (between a number and its unit)

AGENT_ORDER = ("financial", "technical", "market", "risk")
AGENT_LABELS = {"financial": "Financier", "technical": "Technique", "market": "Marché", "risk": "Risques"}
AGENT_SECTION_TITLES = {
    "financial": "Analyse financière",
    "technical": "Analyse technique",
    "market": "Analyse de marché",
    "risk": "Analyse des risques",
}
VERDICT_LABELS = {
    "GO": "Favorable",
    "GO_WITH_CONDITIONS": "Favorable sous conditions",
    "NO_GO": "Défavorable",
}
SEVERITY_LABELS = {"LOW": "Faible", "MEDIUM": "Moyen", "HIGH": "Élevé"}
SEVERITY_ORDER = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}

METRIC_LABELS = {
    # financial
    "initial_investment": "Investissement initial",
    "monthly_operating_cost": "Coûts d'exploitation mensuels",
    "revenue_year1": "Chiffre d'affaires (année 1)",
    "break_even_months": "Point mort",
    "roi_3y": "Retour sur investissement à 3 ans",
    # technical
    "complexity": "Complexité technique",
    "team_size": "Taille de l'équipe",
    "mvp_duration": "Durée de réalisation du MVP",
    "tech_readiness": "Maturité technologique",
    # market
    "tam": "Marché total (TAM)",
    "sam": "Marché adressable (SAM)",
    "som": "Marché atteignable (SOM)",
    "competitors_count": "Concurrents identifiés",
    "demand_level": "Niveau de demande",
    # risk
    "high_risks": "Risques élevés",
    "medium_risks": "Risques moyens",
    "low_risks": "Risques faibles",
    "residual_risk": "Risque résiduel",
}

MONTHS_FR = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
             "septembre", "octobre", "novembre", "décembre")


def esc(text: object) -> str:
    """Escape user/LLM text for a reportlab Paragraph (&, <, >) and keep line breaks."""
    return escape(str(text if text is not None else "")).replace("\r\n", "\n").replace("\n", "<br/>")


def fmt_number(value: float, decimals: int | None = None) -> str:
    """French number: 1 234 567,5 (narrow no-break space, decimal comma)."""
    value = float(value)
    if decimals is None:
        decimals = 0 if abs(value - round(value)) < 1e-9 else 1
    text = f"{value:,.{decimals}f}"
    return text.replace(",", NNBSP).replace(".", ",")


def fmt_money(value: float, currency: str) -> str:
    return f"{fmt_number(round(float(value)), 0)}{NBSP}{currency}"


def fmt_metric(value: float, unit: str, currency: str) -> str:
    unit = (unit or "").strip()
    if unit == currency or re.fullmatch(r"[A-Z]{3}", unit):
        return fmt_money(value, unit)
    if unit == "%":
        return f"{fmt_number(value)}{NBSP}%"
    if unit == "months":
        return f"{fmt_number(value)}{NBSP}mois"
    if unit == "people":
        return f"{fmt_number(value)}{NBSP}{'personne' if float(value) == 1 else 'personnes'}"
    if unit == "1-5":
        return f"{fmt_number(value)}{NBSP}/{NBSP}5"
    if unit in ("count", ""):
        return fmt_number(value)
    return f"{fmt_number(value)}{NBSP}{unit}"


def metric_label(name: str) -> str:
    return METRIC_LABELS.get(name) or (name.replace("_", " ").strip().capitalize() or "—")


def french_date(when: datetime) -> str:
    day = "1er" if when.day == 1 else str(when.day)
    return f"{day} {MONTHS_FR[when.month - 1]} {when.year}"


def ordered_sections(sections: list[dict]) -> list[dict]:
    """financial, technical, market, risk first (contract order), unknown agents after."""
    def key(section: dict) -> tuple[int, str]:
        agent = section.get("agent", "")
        return (AGENT_ORDER.index(agent) if agent in AGENT_ORDER else len(AGENT_ORDER), agent)

    return sorted(sections, key=key)


def agent_label(agent: str) -> str:
    return AGENT_LABELS.get(agent, agent.capitalize() or "—")
