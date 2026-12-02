import json
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.gateways import LoggingCallbackSender, MockAgentsGateway
from app.main import create_app

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"

SAMPLE_BODY = {
    "project_id": "0d3f5a2e-1b7c-4c2d-8e9f-a1b2c3d4e5f6",
    "callback_url": "http://localhost:8001/projects/0d3f5a2e-1b7c-4c2d-8e9f-a1b2c3d4e5f6/analysis",
    "project": {
        "title": "Plateforme de livraison agricole",
        "description": "Une application qui relie les petits agriculteurs aux restaurants de Tunis.",
        "sector": "Agritech",
        "target_market": "Restaurants du Grand Tunis",
        "budget": 50000,
        "currency": "TND",
        "horizon_months": 12,
        "assumptions": None,
    },
}


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(_env_file=None, orch_db=str(tmp_path / "orch.db"))


@pytest.fixture
def make_client(settings) -> Callable[..., TestClient]:
    """Build a TestClient (lifespan started) with injectable gateways; closed at teardown."""
    clients: list[TestClient] = []

    def _make(**gateways) -> TestClient:
        gateways.setdefault("agents", MockAgentsGateway(delays={n: 0.01 for n in ("financial", "technical", "market", "risk")}))
        gateways.setdefault("callback", LoggingCallbackSender())
        client = TestClient(create_app(settings, **gateways))
        client.__enter__()
        clients.append(client)
        return client

    yield _make
    for client in clients:
        client.__exit__(None, None, None)


def wait_for(client: TestClient, analysis_id: str, predicate, timeout: float = 5.0) -> dict:
    deadline = time.monotonic() + timeout
    while True:
        view = client.get(f"/analyses/{analysis_id}").json()
        if predicate(view):
            return view
        if time.monotonic() > deadline:
            raise AssertionError(f"condition not reached; last view: {json.dumps(view)[:500]}")
        time.sleep(0.02)


def finished(view: dict) -> bool:
    return view["status"] in ("DONE", "FAILED")
