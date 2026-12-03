"""GET /projects/{id}/report, the SOAP report client, build_report_request and report generation by the mock."""

import time
import uuid
from pathlib import Path

import pytest
import requests
from lxml import etree
from zeep import Client
from zeep.exceptions import Fault

from app.clients.orchestrator import (
    DONE_AT_S,
    REPORT_UNAVAILABLE_ERROR,
    MockOrchestratorClient,
    get_orchestrator_client,
)
from app.clients.report import (
    ReportNotFound,
    ReportServiceError,
    ReportServiceUnavailable,
    SoapReportClient,
    build_report_request,
)
from app.models import Project
from app.services.analysis import make_in_process_callback

WSDL = Path(__file__).resolve().parents[2] / "contracts" / "report.wsdl"
BRIEF = {
    "title": "Épicerie fine en ligne",
    "description": "Produits du terroir tunisien livrés en 24 h dans le Grand Sfax.",
    "sector": "E-commerce",
    "target_market": "Ménages sfaxiens",
    "budget": 85000.0,
    "currency": "TND",
    "horizon_months": 18,
    "assumptions": None,
}


def new_project(client, **overrides) -> dict:
    response = client.post("/projects", json={**BRIEF, **overrides})
    assert response.status_code == 201
    return response.json()


def set_report(db_session, project_id: str, report_id: str | None) -> None:
    project = db_session.get(Project, project_id)
    project.report_id = report_id
    db_session.commit()


def finished_view(mock: MockOrchestratorClient, fake_clock, project_id: str = None) -> dict:
    project_id = project_id or str(uuid.uuid4())
    analysis_id = mock.start_analysis(project_id, BRIEF, "http://cb")
    fake_clock.advance(DONE_AT_S + 1)
    return mock.get_analysis(analysis_id)


# ---------------------------------------------------------------- GET /projects/{id}/report

def test_download_ok(client, db_session, fake_reports):
    project = new_project(client)
    fake_reports.reports["r-1"] = ("agentverse-epicerie-fine-en-ligne-20261201.pdf", b"%PDF-1.7 contenu")
    set_report(db_session, project["id"], "r-1")

    response = client.get(f"/projects/{project['id']}/report")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == (
        'attachment; filename="agentverse-epicerie-fine-en-ligne-20261201.pdf"'
    )
    assert response.content == b"%PDF-1.7 contenu"


def test_download_404_unknown_project(client):
    response = client.get(f"/projects/{uuid.uuid4()}/report")
    assert response.status_code == 404
    assert response.json() == {"detail": "Project not found"}


def test_download_404_project_without_report(client):
    project = new_project(client)
    response = client.get(f"/projects/{project['id']}/report")
    assert response.status_code == 404
    assert response.json() == {"detail": "No report for this project"}


def test_download_404_report_unknown_to_report_service(client, db_session):
    project = new_project(client)
    set_report(db_session, project["id"], "deleted-report")
    response = client.get(f"/projects/{project['id']}/report")
    assert response.status_code == 404
    assert response.json() == {"detail": "Report not found"}


@pytest.mark.parametrize("error", [ReportServiceUnavailable("down"), ReportServiceError("soap:Server")])
def test_download_502_when_report_service_fails(client, db_session, fake_reports, error):
    project = new_project(client)
    set_report(db_session, project["id"], "r-1")
    fake_reports.fail_with = error
    response = client.get(f"/projects/{project['id']}/report")
    assert response.status_code == 502
    assert response.json() == {"detail": "Report service unavailable"}


def test_content_disposition_is_sanitised(client, db_session, fake_reports):
    project = new_project(client)
    fake_reports.reports["r-1"] = ('evil"\r\nX-Injected: 1.pdf', b"%PDF")
    set_report(db_session, project["id"], "r-1")
    response = client.get(f"/projects/{project['id']}/report")
    assert response.headers["content-disposition"] == 'attachment; filename="evilX-Injected: 1.pdf"'
    assert "x-injected" not in response.headers


# ---------------------------------------------------------------- SoapReportClient error mapping

class FakeService:
    def __init__(self, error=None, result=None):
        self.error, self.result = error, result

    def __getattr__(self, operation):
        def call(**kwargs):
            if self.error:
                raise self.error
            return self.result
        return call


def soap_client_with(service) -> SoapReportClient:
    client = SoapReportClient("http://unused/soap?wsdl")
    client._client = type("Z", (), {"service": service})()
    return client


def test_soap_client_maps_errors():
    with pytest.raises(ReportNotFound):
        soap_client_with(FakeService(Fault("REPORT_NOT_FOUND", code="soap:Client"))).get_report("x")
    with pytest.raises(ReportServiceError) as excinfo:
        soap_client_with(FakeService(Fault("Internal server error", code="soap:Server"))).get_report("x")
    assert not isinstance(excinfo.value, ReportServiceUnavailable)
    with pytest.raises(ReportServiceUnavailable):
        soap_client_with(FakeService(requests.exceptions.ConnectionError("refused"))).get_report("x")
    with pytest.raises(ReportServiceUnavailable):
        soap_client_with(FakeService(requests.exceptions.ReadTimeout("slow"))).generate_report({})


def test_soap_client_returns_values():
    result = type("R", (), {"fileName": "f.pdf", "content": b"%PDF", "reportId": "r-9"})()
    client = soap_client_with(FakeService(result=result))
    assert client.get_report("r-9") == ("f.pdf", b"%PDF")
    assert client.generate_report({"analysisId": "a"}) == "r-9"


def test_soap_client_unreachable_wsdl_is_unavailable_and_retried_later():
    client = SoapReportClient("http://127.0.0.1:9/soap?wsdl", timeout=1)
    for _ in range(2):  # a failed WSDL load is not cached
        with pytest.raises(ReportServiceUnavailable):
            client.get_report("x")
    assert client._client is None


# ---------------------------------------------------------------- build_report_request vs contracts/report.wsdl

@pytest.fixture(scope="module")
def wsdl_client() -> Client:
    return Client(str(WSDL))


def validate_against_wsdl(wsdl_client: Client, payload: dict) -> None:
    element = wsdl_client.get_element("{http://agentverse.local/report/v1}GenerateReportRequest")
    value = element(**payload)  # unknown keys raise TypeError
    element.render(etree.Element("root"), value)  # missing required elements raise ValidationError


def test_build_report_request_matches_wsdl(wsdl_client, fake_clock):
    view = finished_view(MockOrchestratorClient(clock=fake_clock), fake_clock)
    payload = build_report_request(BRIEF, view)
    validate_against_wsdl(wsdl_client, payload)

    assert payload["analysisId"] == view["analysis_id"]
    assert payload["projectId"] == view["project_id"]
    assert payload["projectTitle"] == BRIEF["title"]
    assert payload["targetMarket"] == BRIEF["target_market"]
    assert payload["horizonMonths"] == 18
    assert payload["overallScore"] == view["synthesis"]["overall_score"]
    assert payload["verdict"] == view["synthesis"]["verdict"]
    assert [s["agent"] for s in payload["section"]] == ["financial", "technical", "market", "risk"]
    risk = payload["section"][3]
    assert risk["finding"] == view["agents"]["risk"]["findings"]
    assert risk["recommendation"] == view["agents"]["risk"]["recommendations"]
    assert {m["name"] for m in risk["metric"]} == {"high_risks", "medium_risks", "low_risks", "residual_risk"}
    assert payload["keyRisk"] == view["synthesis"]["key_risks"]
    assert payload["nextStep"] == view["synthesis"]["next_steps"]
    assert payload["missingAgent"] == []


def test_build_report_request_skips_failed_agents(wsdl_client, fake_clock, db_session, client):
    view = finished_view(MockOrchestratorClient(clock=fake_clock), fake_clock)
    view["agents"]["market"] = {**view["agents"]["market"], "status": "FAILED", "score": None, "summary": None,
                                "confidence": None, "findings": [], "recommendations": [], "metrics": []}
    view["synthesis"]["missing_agents"] = ["market"]
    project = db_session.get(Project, new_project(client)["id"])  # accepts a Project row too
    payload = build_report_request(project, view)
    validate_against_wsdl(wsdl_client, payload)
    assert [s["agent"] for s in payload["section"]] == ["financial", "technical", "risk"]
    assert payload["missingAgent"] == ["market"]


def test_build_report_request_requires_synthesis():
    with pytest.raises(ValueError):
        build_report_request(BRIEF, {"analysis_id": "a", "project_id": "p", "agents": {}, "synthesis": None})


# ---------------------------------------------------------------- mock orchestrator + report generation

def test_mock_generates_report_when_done(fake_clock, fake_reports, wsdl_client):
    mock = MockOrchestratorClient(clock=fake_clock, report_client=fake_reports)
    analysis_id = mock.start_analysis("p-1", BRIEF, "http://cb")
    fake_clock.advance(6.6)
    assert mock.get_analysis(analysis_id)["status"] == "RUNNING"
    assert fake_reports.generated == []  # nothing before DONE

    fake_clock.advance(1)
    view = mock.get_analysis(analysis_id)
    assert view["status"] == "DONE"
    assert view["report_id"] == "report-1" and view["error"] is None
    assert mock.get_analysis(analysis_id)["report_id"] == "report-1"
    assert len(fake_reports.generated) == 1  # generated exactly once
    validate_against_wsdl(wsdl_client, fake_reports.generated[0])
    assert mock.final_callback(analysis_id)["report_id"] == "report-1"


@pytest.mark.parametrize(
    "error,expected",
    [
        (ReportServiceUnavailable("connection refused"), REPORT_UNAVAILABLE_ERROR),
        (ReportServiceError("GenerateReport fault: INVALID_REQUEST: verdict"),
         "Rapport non généré : GenerateReport fault: INVALID_REQUEST: verdict"),
    ],
)
def test_mock_report_failure_keeps_done_with_error(fake_clock, fake_reports, error, expected):
    fake_reports.fail_with = error
    mock = MockOrchestratorClient(clock=fake_clock, report_client=fake_reports)
    analysis_id = mock.start_analysis("p-1", BRIEF, "http://cb")
    fake_clock.advance(DONE_AT_S)
    view = mock.get_analysis(analysis_id)
    assert view["status"] == "DONE"
    assert view["synthesis"] is not None
    assert view["report_id"] is None
    assert view["error"] == expected
    callback = mock.final_callback(analysis_id)
    assert callback["status"] == "DONE" and callback["report_id"] is None and callback["error"] == expected


def wait_until_not_analyzing(client, project_id: str) -> dict:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        stored = client.get(f"/projects/{project_id}").json()
        if stored["status"] != "ANALYZING":
            return stored
        time.sleep(0.05)
    raise AssertionError("analysis did not finish")


def test_end_to_end_with_fake_report_service(app, client, fake_clock, session_factory, fake_reports):
    mock = MockOrchestratorClient(clock=fake_clock, on_complete=make_in_process_callback(session_factory),
                                  callback_delay_s=0.05, report_client=fake_reports)
    app.dependency_overrides[get_orchestrator_client] = lambda: mock
    project = new_project(client)
    assert client.post(f"/projects/{project['id']}/analyze").status_code == 202

    stored = wait_until_not_analyzing(client, project["id"])
    assert stored["status"] == "DONE"
    assert stored["report_id"] == "report-1"
    assert stored["last_error"] is None
    fake_clock.advance(DONE_AT_S)  # the callback fired after 0.05 s of real time; move the view's clock too
    view = client.get(f"/projects/{project['id']}/analysis").json()
    assert view["status"] == "DONE" and view["report_id"] == "report-1"
    assert len(fake_reports.generated) == 1  # the callback and the view share one generation

    response = client.get(f"/projects/{project['id']}/report")
    assert response.status_code == 200
    assert response.content.startswith(b"%PDF")


def test_end_to_end_with_report_service_down(app, client, fake_clock, session_factory, fake_reports):
    fake_reports.fail_with = ReportServiceUnavailable("refused")
    mock = MockOrchestratorClient(clock=fake_clock, on_complete=make_in_process_callback(session_factory),
                                  callback_delay_s=0.05, report_client=fake_reports)
    app.dependency_overrides[get_orchestrator_client] = lambda: mock
    project = new_project(client)
    client.post(f"/projects/{project['id']}/analyze")

    stored = wait_until_not_analyzing(client, project["id"])
    assert stored["status"] == "DONE"
    assert stored["overall_score"] is not None and stored["verdict"] is not None
    assert stored["report_id"] is None
    assert stored["last_error"] == REPORT_UNAVAILABLE_ERROR
    assert client.get(f"/projects/{project['id']}/report").json() == {"detail": "No report for this project"}
