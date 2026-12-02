import pytest

from agentverse_agents.common.models import ProjectBrief


@pytest.fixture
def brief() -> ProjectBrief:
    return ProjectBrief(
        project_id="0d3f5a2e-1b7c-4c2d-8e9f-a1b2c3d4e5f6",
        title="Plateforme de livraison agricole",
        description="Une application qui relie les petits agriculteurs aux restaurants de Tunis.",
        sector="Agritech",
        target_market="Restaurants du Grand Tunis",
        budget=50000,
        currency="TND",
        horizon_months=12,
        assumptions="50 restaurants clients la première année.",
    )
