"""HttpOrchestratorClient against httpx.MockTransport, and the mock orchestrator's progression."""

import json
from pathlib import Path

import httpx
import jsonschema
import pytest

from app.clients import mock_analysis
from app.clients.orchestrator import (
    DONE_AT_S,
    AnalysisNotFound,
    HttpOrchestratorClient,
    MockOrchestratorClient,
    OrchestratorError,
    OrchestratorUnavailable,
    build_orchestrator_client,
    get_mock_orchestrator,
)
from app.config import Settings

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "contracts" / "synthesis.schema.json"
BRIEF = {
    "title": "Plateforme de micro-crédit",
    "description": "Une application mobile de micro-crédit pour les PME tunisiennes.",
    "sector": "FinTech",
    "target_market": "PME tunisiennes",
    "budget": 50000.0,
    "currency": "TND",
    "horizon_months": 12,
    "assumptions": None,
}
MANDATORY_METRICS = {
    "financial": {"initial_investment": "TND", "monthly_operating_cost": "TND", "revenue_year1": "TND",
                  "break_even_months": "months", "roi_3y": "%"},
    "technical": {"complexity": "1-5", "team_size": "people", "mvp_duration": "months", "tech_readiness": "%"},
    "market": {"tam": "TND", "sam": "TND", "som": "TND", "competitors_count": "count", "demand_level": "1-5"},
    "risk": {"high_risks": "count", "medium_risks": "count", "low_risks": "count", "residual_risk": "1-5"},
}


@pytest.fixture(scope="module")
def validator():
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())


# ---------------------------------------------------------------- HTTP client

def http_client(handler) -> HttpOrchestratorClient:
    return HttpOrchestratorClient("http://orch:8002/", transport=httpx.MockTransport(handler))


def test_http_start_analysis_sends_contract_body():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["method"], seen["url"] = request.method, str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(202, json={"analysis_id": "a-123", "status": "PENDING"})

    analysis_id = http_client(handler).start_analysis("p-1", BRIEF, "http://localhost:8001/projects/p-1/analysis")
    assert analysis_id == "a-123"
    assert seen["method"] == "POST"
    assert seen["url"] == "http://orch:8002/analyses"
    assert seen["body"] == {
        "project_id": "p-1",
        "callback_url": "http://localhost:8001/projects/p-1/analysis",
        "project": BRIEF,
    }


def test_http_get_analysis_returns_view():
    view = {"analysis_id": "a-1", "status": "RUNNING"}

    def handler(request):
        assert request.method == "GET" and request.url.path == "/analyses/a-1"
        return httpx.Response(200, json=view)

    assert http_client(handler).get_analysis("a-1") == view


def test_http_get_analysis_404_maps_to_not_found():
    with pytest.raises(AnalysisNotFound):
        http_client(lambda r: httpx.Response(404, json={"detail": "Analysis not found"})).get_analysis("x")


@pytest.mark.parametrize("status", [500, 502, 503])
def test_http_5xx_maps_to_unavailable(status):
    client = http_client(lambda r: httpx.Response(status))
    with pytest.raises(OrchestratorUnavailable):
        client.start_analysis("p", BRIEF, "cb")
    with pytest.raises(OrchestratorUnavailable):
        client.get_analysis("a")


@pytest.mark.parametrize("exc", [httpx.ConnectError("refused"), httpx.ReadTimeout("slow")])
def test_http_connection_errors_map_to_unavailable(exc):
    def handler(request):
        raise exc

    with pytest.raises(OrchestratorUnavailable):
        http_client(handler).start_analysis("p", BRIEF, "cb")


def test_http_unexpected_answers_are_orchestrator_errors():
    with pytest.raises(OrchestratorError):
        http_client(lambda r: httpx.Response(422, json={"detail": []})).start_analysis("p", BRIEF, "cb")
    with pytest.raises(OrchestratorError):
        http_client(lambda r: httpx.Response(202, json={"nope": 1})).start_analysis("p", BRIEF, "cb")


def test_http_real_connection_refused_is_unavailable():
    client = HttpOrchestratorClient("http://127.0.0.1:9", timeout=1.0)
    with pytest.raises(OrchestratorUnavailable):
        client.get_analysis("a")


def test_client_selection_by_mode():
    assert isinstance(build_orchestrator_client(Settings(orchestrator_mode="http")), HttpOrchestratorClient)
    assert build_orchestrator_client(Settings(orchestrator_mode="mock")) is get_mock_orchestrator()


# ---------------------------------------------------------------- mock progression

def test_mock_progression(fake_clock, validator):
    mock = MockOrchestratorClient(clock=fake_clock)
    analysis_id = mock.start_analysis("6f1c0b6e-0000-4000-8000-000000000001", BRIEF, "cb")

    def at(seconds: float) -> dict:
        fake_clock.now = mock._runs[analysis_id].started + seconds
        view = mock.get_analysis(analysis_id)
        validator.validate(view)  # contracts/synthesis.schema.json at every step
        return view

    def ok_agents(view) -> list[str]:
        return [name for name, result in view["agents"].items() if result["status"] == "OK"]

    view = at(0.5)
    assert view["status"] == "PENDING" and ok_agents(view) == [] and view["synthesis"] is None

    view = at(1.5)
    assert view["status"] == "RUNNING" and ok_agents(view) == []
    assert at(2.1)["status"] == "RUNNING" and ok_agents(at(2.1)) == ["financial"]
    assert ok_agents(at(3.6)) == ["financial", "technical"]
    view = at(5.1)
    assert view["status"] == "RUNNING" and ok_agents(view) == ["financial", "technical", "market"]
    assert view["synthesis"] is None
    view = at(6.6)
    assert view["status"] == "RUNNING" and len(ok_agents(view)) == 4

    view = at(DONE_AT_S)
    assert view["status"] == "DONE"
    assert view["report_id"] is None and view["error"] is None
    synthesis = view["synthesis"]
    assert synthesis["missing_agents"] == []
    assert synthesis["weights_used"] == {"financial": 0.3, "technical": 0.25, "market": 0.25, "risk": 0.2}
    expected_score = round(sum(synthesis["weights_used"][a] * view["agents"][a]["score"] for a in mock_analysis.AGENTS))
    assert synthesis["overall_score"] == expected_score
    risk_high = sum(f["severity"] == "HIGH" for f in view["agents"]["risk"]["findings"])
    assert synthesis["verdict"] == mock_analysis.verdict_for(expected_score, risk_high)
    assert 4 <= synthesis["executive_summary"].count(". ") + 1 <= 6

    assert mock.final_callback(analysis_id) == {
        "analysis_id": analysis_id, "status": "DONE", "overall_score": synthesis["overall_score"],
        "verdict": synthesis["verdict"], "report_id": None, "error": None,
    }


def test_mock_unknown_analysis():
    with pytest.raises(AnalysisNotFound):
        MockOrchestratorClient().get_analysis("nope")


def test_mock_results_have_mandatory_metrics_and_french_text():
    for agent, metrics in MANDATORY_METRICS.items():
        result = mock_analysis.ok_result(agent, BRIEF, duration_ms=1000)
        assert {m["name"]: m["unit"] for m in result["metrics"]} == metrics
        assert result["findings"] and result["recommendations"]
        assert 0 <= result["score"] <= 100 and 0 <= result["confidence"] <= 1
        assert any(ch in result["summary"] for ch in "éèàù") or " est " in result["summary"]
    risk = mock_analysis.ok_result("risk", BRIEF, duration_ms=1000)
    counts = {m["name"]: m["value"] for m in risk["metrics"]}
    for severity, metric in (("HIGH", "high_risks"), ("MEDIUM", "medium_risks"), ("LOW", "low_risks")):
        assert counts[metric] == sum(f["severity"] == severity for f in risk["findings"])


def test_mock_results_use_project_currency():
    result = mock_analysis.ok_result("market", {**BRIEF, "currency": "EUR"}, duration_ms=1)
    assert {m["unit"] for m in result["metrics"] if m["name"] in ("tam", "sam", "som")} == {"EUR"}


def test_mock_is_deterministic_and_varies_with_brief():
    def scores(brief):
        return [mock_analysis.ok_result(a, brief, 1)["score"] for a in mock_analysis.AGENTS]

    assert scores(BRIEF) == scores(dict(BRIEF))
    assert mock_analysis.ok_result("risk", BRIEF, 1) == mock_analysis.ok_result("risk", dict(BRIEF), 1)
    others = [scores({**BRIEF, "title": f"Projet numéro {i}"}) for i in range(8)]
    assert len({tuple(s) for s in others + [scores(BRIEF)]}) > 1
    assert len({tuple(scores({**BRIEF, "budget": b})) for b in (10_000, 50_000, 250_000)}) > 1


# ---------------------------------------------------------------- §6 synthesis rules

def agent(name, score, findings=(), recs=(), status="OK"):
    return {"agent": name, "status": status, "score": score,
            "findings": [{"title": t, "detail": "d", "severity": s} for t, s in findings],
            "recommendations": list(recs)}


def synth(**agents):
    full = {name: agents.get(name, agent(name, None, status="FAILED")) for name in mock_analysis.AGENTS}
    return mock_analysis.compute_synthesis(full, BRIEF)


@pytest.mark.parametrize("score,verdict", [(100, "GO"), (70, "GO"), (69, "GO_WITH_CONDITIONS"),
                                           (50, "GO_WITH_CONDITIONS"), (49, "NO_GO"), (0, "NO_GO")])
def test_verdict_thresholds(score, verdict):
    result = synth(**{a: agent(a, score) for a in mock_analysis.AGENTS})
    assert result["overall_score"] == score
    assert result["verdict"] == verdict


def test_two_high_risk_findings_cap_go():
    risk = agent("risk", 90, findings=[("R1", "HIGH"), ("R2", "HIGH")])
    others = {a: agent(a, 90) for a in ("financial", "technical", "market")}
    assert synth(risk=risk, **others)["verdict"] == "GO_WITH_CONDITIONS"
    one_high = agent("risk", 90, findings=[("R1", "HIGH"), ("R2", "MEDIUM")])
    assert synth(risk=one_high, **others)["verdict"] == "GO"
    # HIGH findings from other agents do not trigger the cap.
    fin = agent("financial", 90, findings=[("F1", "HIGH"), ("F2", "HIGH")])
    assert synth(financial=fin, risk=agent("risk", 90), technical=agent("technical", 90),
                 market=agent("market", 90))["verdict"] == "GO"


def test_weights_renormalised_and_missing_agents():
    result = synth(financial=agent("financial", 80), technical=agent("technical", 60), risk=agent("risk", 40))
    assert result["missing_agents"] == ["market"]
    assert result["weights_used"] == {"financial": 0.4, "technical": 0.3333, "risk": 0.2667}
    assert result["overall_score"] == round(0.3 / 0.75 * 80 + 0.25 / 0.75 * 60 + 0.2 / 0.75 * 40)
    assert "marché" in result["executive_summary"]


def test_fewer_than_three_ok_agents_gives_no_synthesis():
    assert synth(financial=agent("financial", 80), risk=agent("risk", 80)) is None


def test_key_risks_and_next_steps_ordering():
    result = synth(
        financial=agent("financial", 60, findings=[("Trésorerie", "HIGH"), ("Prix", "LOW")],
                        recs=["Plan de trésorerie", "Réserve"]),
        technical=agent("technical", 60, findings=[("Recrutement", "MEDIUM"), ("Sécurité", "HIGH")],
                        recs=["MVP réduit"]),
        market=agent("market", 60, findings=[("Concurrence", "MEDIUM"), ("trésorerie", "MEDIUM")],
                     recs=["Entretiens clients", "plan de trésorerie"]),
        risk=agent("risk", 60, findings=[("Réglementation", "HIGH"), ("Change", "MEDIUM")],
                   recs=["Conseil juridique", "Assurance", "Jalons"]),
    )
    # HIGH first (risk agent first on ties), then MEDIUM; case-insensitive dedupe; max 5; LOW excluded.
    assert result["key_risks"] == ["Réglementation", "Trésorerie", "Sécurité", "Change", "Recrutement"]
    # Risk mitigations first, then other agents; dedupe; max 6.
    assert result["next_steps"] == ["Conseil juridique", "Assurance", "Jalons", "Plan de trésorerie",
                                    "Réserve", "MVP réduit"]
