"""CT-06 calibration: the mock agents stay coherent with each other and with the brief."""

import pytest

from agentverse_agents.common.heuristics import deep_tech, is_digital, is_small_local, typical_need
from agentverse_agents.common.models import ProjectBrief, Severity
from agentverse_agents.financial.mock import analyze as financial
from agentverse_agents.financial.mock import owner_revenue
from agentverse_agents.market.mock import analyze as market
from agentverse_agents.risk.mock import analyze as risk
from agentverse_agents.technical.mock import analyze as technical

BIKE_SHOP = ProjectBrief(
    title="Atelier de réparation de vélos à Sousse",
    description="Un atelier de quartier qui répare et entretient les vélos, avec un service de récupération à "
                "domicile et la vente de pièces d'occasion. Les cyclistes manquent d'un réparateur fiable.",
    sector="Services", target_market="Cyclistes et familles de Sousse", budget=15000, horizon_months=12,
    assumptions="Un mécanicien salarié ; 120 réparations par mois à 25 TND en moyenne.",
)
AI_TINY = ProjectBrief(
    title="Plateforme d'IA de diagnostic médical",
    description="Une plateforme d'intelligence artificielle (deep learning) qui analyse les images médicales et les "
                "données de santé des patients, avec une application mobile et des capteurs connectés.",
    sector="Santé", target_market="Hôpitaux et cliniques d'Afrique", budget=5000, horizon_months=6,
)
SHOP_ONLINE = ProjectBrief(
    title="Boutique en ligne d'artisanat tunisien",
    description="Une boutique en ligne qui vend l'artisanat tunisien à la diaspora, avec paiement en ligne et "
                "livraison internationale. Les artisans manquent de débouchés.",
    sector="E-commerce", target_market="Diaspora tunisienne en Europe", budget=120000, horizon_months=18,
    assumptions="Panier moyen de 180 TND ; 300 commandes par mois la deuxième année.",
)


def metrics(out) -> dict[str, float]:
    return {m.name: m.value for m in out.metrics}


def test_shared_heuristics():
    assert not is_digital(BIKE_SHOP) and is_small_local(BIKE_SHOP) and typical_need(BIKE_SHOP) == 15_000
    assert is_digital(AI_TINY) and set(deep_tech(AI_TINY)) == {"intelligence artificielle", "objets connectés"}
    assert typical_need(AI_TINY) == pytest.approx(120_000 * 1.4 ** 2)
    assert is_digital(SHOP_ONLINE) and not is_small_local(SHOP_ONLINE) and typical_need(SHOP_ONLINE) == 60_000


@pytest.mark.parametrize(
    ("assumptions", "monthly"),
    [
        ("Un mécanicien salarié ; 120 réparations par mois à 25 TND en moyenne.", 3000),
        ("Panier moyen de 180 TND ; 300 commandes par mois la deuxième année.", 54000),
        ("Chiffre d'affaires de 3 000 TND par mois.", 3000),
        ("50 restaurants clients la première année ; commission de 8 % par commande.", None),
        (None, None),
    ],
)
def test_owner_revenue_parsing(assumptions, monthly):
    parsed = owner_revenue(BIKE_SHOP.model_copy(update={"assumptions": assumptions}))
    assert (parsed.monthly if parsed else None) == monthly


def test_owner_revenue_is_prudent_and_ramped():
    year2 = owner_revenue(SHOP_ONLINE)
    assert year2.year1 == pytest.approx(54000 * 12 * 0.35 * 0.7)  # year-2 level: slower ramp
    out = financial(SHOP_ONLINE)
    assert metrics(out)["revenue_year1"] == pytest.approx(round(year2.year1 / 100) * 100)
    assert "300 × 180 TND par mois" in " ".join(f.detail for f in out.findings)


def test_financial_investment_follows_need_not_budget():
    investment = metrics(financial(AI_TINY))["initial_investment"]
    assert 0.85 * typical_need(AI_TINY) - 100 <= investment <= 1.2 * typical_need(AI_TINY) + 100
    assert financial(AI_TINY).findings[0].title == "Sous-financement du projet"


def test_financial_and_technical_agree_on_underfunding():
    """Both agents flag the tiny-budget AI platform, instead of one saying the budget is enough."""
    fin, tech = financial(AI_TINY), technical(AI_TINY)
    assert any(f.title == "Sous-financement du projet" and f.severity is Severity.HIGH for f in fin.findings)
    assert any(f.title == "Budget insuffisant pour l'équipe du MVP" and f.severity is Severity.HIGH for f in tech.findings)


def test_assumption_statements_are_not_risks():
    for out in (financial(BIKE_SHOP), market(BIKE_SHOP)):
        for f in out.findings:
            if f.title.startswith("Hypothèses"):
                assert f.severity is Severity.LOW


def test_non_digital_project():
    tech = technical(BIKE_SHOP)
    assert metrics(tech) == {"complexity": 1.0, "team_size": metrics(tech)["team_size"], "mvp_duration":
                             metrics(tech)["mvp_duration"], "tech_readiness": 95.0}
    assert metrics(tech)["team_size"] <= 3 and metrics(tech)["mvp_duration"] <= 3
    text = " ".join([tech.summary] + [f.detail for f in tech.findings])
    assert "React" not in text and "Budget insuffisant" not in text
    risk_titles = [f.title for f in risk(BIKE_SHOP).findings]
    assert "Dépendance aux fournisseurs" in risk_titles and "Dépendance à des plateformes tierces" not in risk_titles


def test_local_market_scale():
    m = metrics(market(BIKE_SHOP))
    assert m["tam"] <= 10e6 and m["tam"] >= m["sam"] >= m["som"] > 0
    assert metrics(market(SHOP_ONLINE))["tam"] >= 100e6


def test_scores_spread_sensibly():
    """Average of the four mock agents: the tiny-budget AI platform is clearly the weakest."""
    def mean(b):
        return sum(f(b).score for f in (financial, technical, market, risk)) / 4

    assert mean(AI_TINY) < 45 < mean(BIKE_SHOP)
    assert mean(AI_TINY) < 45 < mean(SHOP_ONLINE)
