"""POST /analyze, GET /analysis (proxy), PATCH /analysis (callback)."""

import time
import uuid

import pytest

from app.clients.orchestrator import MockOrchestratorClient, OrchestratorUnavailable, get_orchestrator_client
from app.models import Project, ProjectStatus
from app.services.analysis import make_in_process_callback

TOKEN = {"X-Internal-Token": "dev-internal-token"}


def new_project(client, **overrides) -> dict:
    body = {
        "title": "Plateforme de micro-crédit",
        "description": "Une application mobile de micro-crédit pour les PME tunisiennes.",
        "sector": "FinTech",
        "target_market": "PME tunisiennes",
        "budget": 50000,
        **overrides,
    }
    response = client.post("/projects", json=body)
    assert response.status_code == 201
    return response.json()


def analyze(client, project_id: str) -> dict:
    response = client.post(f"/projects/{project_id}/analyze")
    assert response.status_code == 202, response.text
    return response.json()


# ---------- POST /projects/{id}/analyze ----------

def test_analyze_happy_path(client, mock_orchestrator):
    project = new_project(client, assumptions="Taux de conversion de 3 %")
    accepted = analyze(client, project["id"])
    assert accepted["project_id"] == project["id"]
    assert accepted["status"] == "ANALYZING"
    uuid.UUID(accepted["analysis_id"])

    stored = client.get(f"/projects/{project['id']}").json()
    assert stored["status"] == "ANALYZING"
    assert stored["analysis_id"] == accepted["analysis_id"]

    run = mock_orchestrator._runs[accepted["analysis_id"]]
    assert run.callback_url == f"http://localhost:8001/projects/{project['id']}/analysis"
    assert run.brief == {
        "title": project["title"], "description": project["description"], "sector": "FinTech",
        "target_market": "PME tunisiennes", "budget": 50000.0, "currency": "TND", "horizon_months": 12,
        "assumptions": "Taux de conversion de 3 %",
    }


def test_analyze_clears_previous_results_on_rerun(client, db_session):
    project = new_project(client)
    db_project = db_session.get(Project, project["id"])
    db_project.status = ProjectStatus.DONE.value
    db_project.analysis_id, db_project.report_id = "old-analysis", "old-report"
    db_project.overall_score, db_project.verdict, db_project.last_error = 81, "GO", "old error"
    db_session.commit()

    accepted = analyze(client, project["id"])
    stored = client.get(f"/projects/{project['id']}").json()
    assert stored["status"] == "ANALYZING"
    assert stored["analysis_id"] == accepted["analysis_id"] != "old-analysis"
    assert stored["report_id"] is None and stored["overall_score"] is None
    assert stored["verdict"] is None and stored["last_error"] is None


def test_analyze_409_when_already_analyzing(client):
    project = new_project(client)
    first = analyze(client, project["id"])
    response = client.post(f"/projects/{project['id']}/analyze")
    assert response.status_code == 409
    assert response.json() == {"detail": "Project is being analyzed"}
    assert client.get(f"/projects/{project['id']}").json()["analysis_id"] == first["analysis_id"]


def test_analyze_404_unknown_project(client):
    assert client.post(f"/projects/{uuid.uuid4()}/analyze").status_code == 404


class DownOrchestrator:
    def start_analysis(self, project_id, brief, callback_url):
        raise OrchestratorUnavailable("connection refused")

    def get_analysis(self, analysis_id):
        raise OrchestratorUnavailable("connection refused")


def test_analyze_502_when_orchestrator_down_leaves_project_unchanged(app, client):
    project = new_project(client)
    app.dependency_overrides[get_orchestrator_client] = DownOrchestrator
    response = client.post(f"/projects/{project['id']}/analyze")
    assert response.status_code == 502
    assert response.json() == {"detail": "Orchestrator unavailable"}
    assert client.get(f"/projects/{project['id']}").json() == project


# ---------- GET /projects/{id}/analysis ----------

def test_get_analysis_404_without_analysis(client):
    project = new_project(client)
    response = client.get(f"/projects/{project['id']}/analysis")
    assert response.status_code == 404
    assert response.json() == {"detail": "No analysis for this project"}


def test_get_analysis_proxies_view(client, fake_clock):
    project = new_project(client)
    accepted = analyze(client, project["id"])
    fake_clock.advance(3)
    view = client.get(f"/projects/{project['id']}/analysis").json()
    assert view["analysis_id"] == accepted["analysis_id"]
    assert view["project_id"] == project["id"]
    assert view["status"] == "RUNNING"


def test_get_analysis_404_when_orchestrator_forgot_it(client, db_session):
    project = new_project(client)
    db_project = db_session.get(Project, project["id"])
    db_project.analysis_id = "unknown-to-orchestrator"
    db_session.commit()
    response = client.get(f"/projects/{project['id']}/analysis")
    assert response.status_code == 404
    assert response.json() == {"detail": "Analysis not found"}


def test_get_analysis_502_when_orchestrator_down(app, client):
    project = new_project(client)
    analyze(client, project["id"])
    app.dependency_overrides[get_orchestrator_client] = DownOrchestrator
    assert client.get(f"/projects/{project['id']}/analysis").status_code == 502


# ---------- PATCH /projects/{id}/analysis (callback) ----------

def started(client) -> tuple[dict, str]:
    project = new_project(client)
    return project, analyze(client, project["id"])["analysis_id"]


@pytest.mark.parametrize("headers", [{}, {"X-Internal-Token": "wrong"}, {"X-Internal-Token": ""}])
def test_callback_401_without_valid_token(client, headers):
    project, analysis_id = started(client)
    response = client.patch(
        f"/projects/{project['id']}/analysis", json={"analysis_id": analysis_id, "status": "DONE"}, headers=headers
    )
    assert response.status_code == 401
    assert client.get(f"/projects/{project['id']}").json()["status"] == "ANALYZING"


def test_callback_401_checked_before_body_validation(client):
    project, _ = started(client)
    assert client.patch(f"/projects/{project['id']}/analysis", json={"bad": 1}).status_code == 401


def test_callback_404_unknown_project(client):
    response = client.patch(
        f"/projects/{uuid.uuid4()}/analysis", json={"analysis_id": "x", "status": "DONE"}, headers=TOKEN
    )
    assert response.status_code == 404


def test_callback_409_stale_analysis_id(client):
    project, _ = started(client)
    response = client.patch(
        f"/projects/{project['id']}/analysis", json={"analysis_id": "an-old-one", "status": "DONE"}, headers=TOKEN
    )
    assert response.status_code == 409
    assert client.get(f"/projects/{project['id']}").json()["status"] == "ANALYZING"


def test_callback_422_invalid_body(client):
    project, analysis_id = started(client)
    for body in ({"analysis_id": analysis_id, "status": "RUNNING"},
                 {"analysis_id": analysis_id, "status": "DONE", "overall_score": 101},
                 {"analysis_id": analysis_id, "status": "DONE", "verdict": "MAYBE"}):
        assert client.patch(f"/projects/{project['id']}/analysis", json=body, headers=TOKEN).status_code == 422


def test_callback_done_updates_project(client):
    project, analysis_id = started(client)
    body = {"analysis_id": analysis_id, "status": "DONE", "overall_score": 72, "verdict": "GO",
            "report_id": "c0ffee00-0000-4000-8000-000000000000", "error": None}
    response = client.patch(f"/projects/{project['id']}/analysis", json=body, headers=TOKEN)
    assert response.status_code == 200
    updated = response.json()
    assert updated["status"] == "DONE"
    assert updated["overall_score"] == 72
    assert updated["verdict"] == "GO"
    assert updated["report_id"] == body["report_id"]
    assert updated["last_error"] is None
    assert updated["analysis_id"] == analysis_id
    assert client.get(f"/projects/{project['id']}").json() == updated


def test_callback_done_without_report_keeps_error(client):
    project, analysis_id = started(client)
    body = {"analysis_id": analysis_id, "status": "DONE", "overall_score": 55, "verdict": "GO_WITH_CONDITIONS",
            "report_id": None, "error": "Report generation failed"}
    updated = client.patch(f"/projects/{project['id']}/analysis", json=body, headers=TOKEN).json()
    assert updated["status"] == "DONE" and updated["report_id"] is None
    assert updated["last_error"] == "Report generation failed"


def test_callback_failed_updates_project_and_allows_rerun(client):
    project, analysis_id = started(client)
    body = {"analysis_id": analysis_id, "status": "FAILED", "overall_score": None, "verdict": None,
            "report_id": None, "error": "Only 2 agents succeeded"}
    updated = client.patch(f"/projects/{project['id']}/analysis", json=body, headers=TOKEN).json()
    assert updated["status"] == "FAILED"
    assert updated["overall_score"] is None and updated["verdict"] is None
    assert updated["last_error"] == "Only 2 agents succeeded"
    # FAILED → a new analysis can be started; the old analysis_id is then stale.
    rerun = analyze(client, project["id"])
    assert rerun["analysis_id"] != analysis_id
    stale = client.patch(f"/projects/{project['id']}/analysis", json=body, headers=TOKEN)
    assert stale.status_code == 409


# ---------- mock orchestrator: in-process callback ----------

def test_mock_delivers_callback_in_process(app, client, fake_clock, session_factory):
    mock = MockOrchestratorClient(
        clock=fake_clock, on_complete=make_in_process_callback(session_factory), callback_delay_s=0.05
    )
    app.dependency_overrides[get_orchestrator_client] = lambda: mock
    project = new_project(client)
    analysis_id = analyze(client, project["id"])["analysis_id"]

    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        stored = client.get(f"/projects/{project['id']}").json()
        if stored["status"] != "ANALYZING":
            break
        time.sleep(0.05)

    expected = mock.final_callback(analysis_id)
    assert stored["status"] == "DONE"
    assert stored["overall_score"] == expected["overall_score"]
    assert stored["verdict"] == expected["verdict"]
    assert stored["report_id"] is None


# ---------- lost callback: reconcile from the proxied view (CT-05) ----------

class FixedViewOrchestrator:
    """Real-orchestrator stand-in: start returns `analysis_id`, the view is whatever the test sets."""

    def __init__(self, analysis_id: str = "a-lost-callback"):
        self.analysis_id = analysis_id
        self.view: dict = {}

    def start_analysis(self, project_id, brief, callback_url):
        return self.analysis_id

    def get_analysis(self, analysis_id):
        return self.view


def view_for(project_id: str, analysis_id: str, status: str, **extra) -> dict:
    return {"analysis_id": analysis_id, "project_id": project_id, "status": status, "agents": {},
            "synthesis": None, "report_id": None, "error": None, **extra}


@pytest.fixture
def lost_callback(app, client):
    orchestrator = FixedViewOrchestrator()
    app.dependency_overrides[get_orchestrator_client] = lambda: orchestrator
    project = new_project(client)
    analyze(client, project["id"])
    return orchestrator, project["id"]


def test_finished_view_without_callback_completes_the_project(client, lost_callback):
    orchestrator, project_id = lost_callback
    synthesis = {"overall_score": 64, "verdict": "GO_WITH_CONDITIONS", "executive_summary": "x", "key_risks": [],
                 "next_steps": [], "missing_agents": [], "weights_used": {}}
    orchestrator.view = view_for(project_id, "a-lost-callback", "DONE", synthesis=synthesis, report_id="r-9")

    view = client.get(f"/projects/{project_id}/analysis").json()
    assert view == orchestrator.view  # still proxied as-is
    project = client.get(f"/projects/{project_id}").json()
    assert project["status"] == "DONE"
    assert (project["overall_score"], project["verdict"], project["report_id"]) == (64, "GO_WITH_CONDITIONS", "r-9")
    # a late callback for the same analysis is still accepted (idempotent)
    late = client.patch(f"/projects/{project_id}/analysis", headers=TOKEN,
                        json={"analysis_id": "a-lost-callback", "status": "DONE", "overall_score": 64,
                              "verdict": "GO_WITH_CONDITIONS", "report_id": "r-9", "error": None})
    assert late.status_code == 200 and late.json()["status"] == "DONE"


def test_failed_view_without_callback_unblocks_the_project(client, lost_callback):
    orchestrator, project_id = lost_callback
    orchestrator.view = view_for(project_id, "a-lost-callback", "FAILED", error="Analyse annulée (arrêt du service)")

    client.get(f"/projects/{project_id}/analysis")
    project = client.get(f"/projects/{project_id}").json()
    assert project["status"] == "FAILED"
    assert project["last_error"] == "Analyse annulée (arrêt du service)"
    assert client.post(f"/projects/{project_id}/analyze").status_code == 202  # can be relaunched again


@pytest.mark.parametrize(
    "status,analysis_id",
    [("RUNNING", "a-lost-callback"), ("PENDING", "a-lost-callback"), ("DONE", "an-older-analysis")],
)
def test_view_not_applied_when_running_or_stale(client, lost_callback, status, analysis_id):
    orchestrator, project_id = lost_callback
    orchestrator.view = view_for(project_id, analysis_id, status)
    client.get(f"/projects/{project_id}/analysis")
    assert client.get(f"/projects/{project_id}").json()["status"] == "ANALYZING"


def test_invalid_view_is_ignored(client, lost_callback):
    orchestrator, project_id = lost_callback
    orchestrator.view = view_for(project_id, "a-lost-callback", "DONE", synthesis={"overall_score": 500, "verdict": "MAYBE"})
    assert client.get(f"/projects/{project_id}/analysis").status_code == 200
    assert client.get(f"/projects/{project_id}").json()["status"] == "ANALYZING"
