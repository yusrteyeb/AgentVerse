import copy
import json

import yaml
from jsonschema import Draft202012Validator

from app.gateways import LoggingCallbackSender, MockAgentsGateway
from app.schemas import AgentResult

from .conftest import CONTRACTS, SAMPLE_BODY, finished, wait_for

HTTP_METHODS = {"get", "post", "put", "patch", "delete"}


def schema_validator() -> Draft202012Validator:
    schema = json.loads((CONTRACTS / "synthesis.schema.json").read_text(encoding="utf-8"))
    return Draft202012Validator(schema)


def test_every_contract_operation_exists(make_client):
    contract = yaml.safe_load((CONTRACTS / "orchestrator.openapi.yaml").read_text(encoding="utf-8"))
    app_paths = make_client().app.openapi()["paths"]
    expected = {(path, m) for path, item in contract["paths"].items() for m in item if m in HTTP_METHODS}
    actual = {(path, m) for path, item in app_paths.items() for m in item if m in HTTP_METHODS}
    assert expected <= actual, expected - actual
    assert "202" in app_paths["/analyses"]["post"]["responses"]


def test_health(make_client):
    body = make_client().get("/health").json()
    assert body == {"status": "ok", "service": "orchestrator",
                    "agents": {"financial": "up", "technical": "up", "market": "up", "risk": "up"}}


def test_full_mock_run_matches_schema(make_client):
    callback = LoggingCallbackSender()
    client = make_client(callback=callback)
    resp = client.post("/analyses", json=SAMPLE_BODY)
    assert resp.status_code == 202
    accepted = resp.json()
    assert accepted["status"] == "PENDING"

    view = wait_for(client, accepted["analysis_id"], finished)
    errors = [e.message for e in schema_validator().iter_errors(view)]
    assert not errors, errors
    assert view["status"] == "DONE" and view["error"] is None
    assert view["report_id"].startswith("mock-")
    assert all(a["status"] == "OK" and a["duration_ms"] is not None for a in view["agents"].values())
    synthesis = view["synthesis"]
    assert synthesis["missing_agents"] == [] and len(synthesis["weights_used"]) == 4
    assert synthesis["verdict"] in ("GO", "GO_WITH_CONDITIONS", "NO_GO")

    # Callback carries the final state.
    url, payload = callback.sent[-1]
    assert url == SAMPLE_BODY["callback_url"]
    assert payload.model_dump(mode="json") == {
        "analysis_id": accepted["analysis_id"], "status": "DONE", "overall_score": synthesis["overall_score"],
        "verdict": synthesis["verdict"], "report_id": view["report_id"], "error": None,
    }


def test_progressive_state_is_visible(make_client):
    agents = MockAgentsGateway(delays={"financial": 0.0, "technical": 0.0, "market": 0.8, "risk": 0.8})
    client = make_client(agents=agents)
    analysis_id = client.post("/analyses", json=SAMPLE_BODY).json()["analysis_id"]

    view = wait_for(client, analysis_id, lambda v: v["agents"]["financial"]["status"] == "OK")
    assert view["status"] == "RUNNING"
    assert view["agents"]["market"]["status"] == "PENDING" and view["agents"]["risk"]["status"] == "PENDING"
    assert view["synthesis"] is None
    assert not list(schema_validator().iter_errors(view))  # intermediate states are valid too

    assert wait_for(client, analysis_id, finished)["status"] == "DONE"


class FailingAgents(MockAgentsGateway):
    def __init__(self, failing: set[str]) -> None:
        super().__init__(delays={n: 0.0 for n in ("financial", "technical", "market", "risk")})
        self.failing = failing

    async def analyze(self, agent_name, analysis_id, brief, project_id="") -> AgentResult:
        if agent_name in self.failing:
            raise RuntimeError(f"{agent_name} unavailable")
        return await super().analyze(agent_name, analysis_id, brief, project_id)


def test_one_failed_agent_still_done(make_client):
    client = make_client(agents=FailingAgents({"market"}))
    view = wait_for(client, client.post("/analyses", json=SAMPLE_BODY).json()["analysis_id"], finished)
    assert view["status"] == "DONE"
    assert view["agents"]["market"] | {"duration_ms": None} == {
        "agent": "market", "status": "FAILED", "score": None, "summary": None, "confidence": None,
        "findings": [], "recommendations": [], "metrics": [], "error": "market unavailable", "duration_ms": None,
    }
    assert view["synthesis"]["missing_agents"] == ["market"]
    assert set(view["synthesis"]["weights_used"]) == {"financial", "technical", "risk"}
    assert not list(schema_validator().iter_errors(view))


def test_too_few_agents_fails_without_report(make_client):
    callback = LoggingCallbackSender()
    client = make_client(agents=FailingAgents({"market", "risk"}), callback=callback)
    view = wait_for(client, client.post("/analyses", json=SAMPLE_BODY).json()["analysis_id"], finished)
    assert view["status"] == "FAILED"
    assert view["synthesis"] is None and view["report_id"] is None
    assert view["error"] == "Analyse incomplète : seulement 2 agents sur 4 ont répondu (minimum 3)"
    assert not list(schema_validator().iter_errors(view))
    assert callback.sent[-1][1].status == "FAILED" and callback.sent[-1][1].verdict is None


class BrokenReport:
    async def generate(self, project, view):
        raise ConnectionError("report service down")


def test_report_failure_is_done_without_report(make_client):
    client = make_client(report=BrokenReport())
    view = wait_for(client, client.post("/analyses", json=SAMPLE_BODY).json()["analysis_id"], finished)
    assert view["status"] == "DONE" and view["report_id"] is None
    assert view["synthesis"] is not None
    assert view["error"] == "Rapport non généré : ConnectionError: report service down"


def test_list_by_project(make_client):
    client = make_client()
    first = client.post("/analyses", json=SAMPLE_BODY).json()["analysis_id"]
    other = copy.deepcopy(SAMPLE_BODY) | {"project_id": "other-project"}
    client.post("/analyses", json=other)

    items = client.get("/analyses", params={"project_id": SAMPLE_BODY["project_id"]}).json()["items"]
    assert [i["analysis_id"] for i in items] == [first]
    assert set(items[0]) == {"analysis_id", "project_id", "status", "created_at"}
    assert len(client.get("/analyses").json()["items"]) == 2


def test_unknown_analysis_is_404(make_client):
    resp = make_client().get("/analyses/does-not-exist")
    assert resp.status_code == 404 and resp.json() == {"detail": "Analysis not found"}


def test_invalid_bodies_are_422(make_client):
    client = make_client()
    bad_title = copy.deepcopy(SAMPLE_BODY)
    bad_title["project"]["title"] = "ab"
    bad_currency = copy.deepcopy(SAMPLE_BODY)
    bad_currency["project"]["currency"] = "dinar"
    extra = copy.deepcopy(SAMPLE_BODY) | {"unexpected": 1}
    bad_url = copy.deepcopy(SAMPLE_BODY) | {"callback_url": "ftp://x"}
    missing = {k: v for k, v in SAMPLE_BODY.items() if k != "project"}
    for body in (bad_title, bad_currency, extra, bad_url, missing):
        assert client.post("/analyses", json=body).status_code == 422, body
    assert client.get("/analyses").json()["items"] == []
