"""SoapReportGateway / build_report_request against contracts/report.wsdl (zeep, no network)."""

import base64
from datetime import UTC, datetime

import httpx
import pytest
import requests
import zeep
from lxml import etree
from zeep.transports import Transport

from app.config import Settings
from app.gateways import (
    LoggingCallbackSender,
    ReportGenerationError,
    SoapReportGateway,
    build_report_request,
)
from app.schemas import (
    AgentResult,
    AgentsResults,
    AgentStatus,
    AnalysisStatus,
    AnalysisView,
    Finding,
    Metric,
    ProjectBrief,
    Severity,
    Synthesis,
    Verdict,
)

from .conftest import CONTRACTS, SAMPLE_BODY, finished, wait_for

NS = "http://agentverse.local/report/v1"
WSDL = str(CONTRACTS / "report.wsdl")
BRIEF = ProjectBrief.model_validate(SAMPLE_BODY["project"])


def ok(name: str, score: int) -> AgentResult:
    return AgentResult(
        agent=name, status=AgentStatus.OK, score=score, summary=f"Résumé {name} <&>", confidence=0.65,
        findings=[Finding(title=f"Risque {name}", detail="Détail", severity=Severity.HIGH),
                  Finding(title="Autre", detail="d", severity=Severity.LOW)],
        recommendations=[f"Action {name}"],
        metrics=[Metric(name="m1", value=12.5, unit="TND"), Metric(name="m2", value=3, unit="1-5")],
        duration_ms=120,
    )


def failed(name: str) -> AgentResult:
    return AgentResult(agent=name, status=AgentStatus.FAILED, error="UNAVAILABLE: down", duration_ms=5)


def view(agents: dict[str, AgentResult], missing: list[str]) -> AnalysisView:
    now = datetime.now(UTC)
    return AnalysisView(
        analysis_id="a-1", project_id="p-1", status=AnalysisStatus.RUNNING, created_at=now, updated_at=now,
        agents=AgentsResults(**agents),
        synthesis=Synthesis(
            overall_score=64, verdict=Verdict.GO_WITH_CONDITIONS, executive_summary="Synthèse.",
            key_risks=["Risque risk", "Risque financial"], next_steps=["Action risk"],
            missing_agents=missing, weights_used={n: 0.25 for n in agents if n not in missing},
        ),
    )


FULL = view({n: ok(n, s) for n, s in zip(("financial", "technical", "market", "risk"), (70, 60, 55, 65))}, [])
PARTIAL = view(
    {"financial": ok("financial", 70), "technical": failed("technical"), "market": ok("market", 55),
     "risk": failed("risk")},
    ["technical", "risk"],
)


@pytest.fixture(scope="module")
def client() -> zeep.Client:
    return zeep.Client(WSDL)


def render(client: zeep.Client, payload: dict) -> etree._Element:
    """Build the full SOAP envelope (fails on missing/invalid fields) and return GenerateReportRequest."""
    envelope = client.create_message(client.service, "GenerateReport", **payload)
    return envelope.find(f".//{{{NS}}}GenerateReportRequest")


@pytest.mark.parametrize(("analysis", "sections"), [(FULL, 4), (PARTIAL, 2)])
def test_request_matches_wsdl(client, analysis, sections):
    payload = build_report_request(BRIEF, analysis)
    client.get_element(f"{{{NS}}}GenerateReportRequest")(**payload)  # ticket check: doesn't raise
    node = render(client, payload)
    assert len(node.findall(f"{{{NS}}}section")) == sections
    # XSD sequence order is respected by zeep; spot-check the mapped values.
    get = lambda tag: node.find(f"{{{NS}}}{tag}").text  # noqa: E731
    assert (get("analysisId"), get("projectId"), get("projectTitle")) == ("a-1", "p-1", BRIEF.title)
    assert (get("targetMarket"), get("budget"), get("horizonMonths")) == (BRIEF.target_market, "50000.0", "12")
    assert (get("overallScore"), get("verdict"), get("currency")) == ("64", "GO_WITH_CONDITIONS", "TND")


def test_partial_mapping():
    payload = build_report_request(BRIEF, PARTIAL)
    assert [s["agent"] for s in payload["section"]] == ["financial", "market"]
    assert payload["missingAgent"] == ["technical", "risk"]
    section = payload["section"][0]
    assert section == {
        "agent": "financial", "score": 70, "summary": "Résumé financial <&>", "confidence": 0.65,
        "finding": [{"title": "Risque financial", "detail": "Détail", "severity": "HIGH"},
                    {"title": "Autre", "detail": "d", "severity": "LOW"}],
        "recommendation": ["Action financial"],
        "metric": [{"name": "m1", "value": 12.5, "unit": "TND"}, {"name": "m2", "value": 3.0, "unit": "1-5"}],
    }
    assert payload["keyRisk"] == ["Risque risk", "Risque financial"] and payload["nextStep"] == ["Action risk"]


def test_full_order_and_assumptions_none():
    payload = build_report_request(BRIEF, FULL)
    assert [s["agent"] for s in payload["section"]] == ["financial", "technical", "market", "risk"]
    assert payload["missingAgent"] == []


def test_request_needs_synthesis():
    with pytest.raises(ValueError):
        build_report_request(BRIEF, FULL.model_copy(update={"synthesis": None}))


# --------------------------------------------------------------------------- gateway with a fake transport

GENERATE_OK = f"""<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/" xmlns:tns="{NS}">
  <soap:Body><tns:GenerateReportResponse>
    <tns:reportId>r-123</tns:reportId><tns:fileName>agentverse-x-20261201.pdf</tns:fileName>
    <tns:sizeBytes>2048</tns:sizeBytes><tns:createdAt>2026-12-01T10:00:00Z</tns:createdAt>
  </tns:GenerateReportResponse></soap:Body>
</soap:Envelope>"""

FAULT = """<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body><soap:Fault><faultcode>soap:Client</faultcode>
    <faultstring>INVALID_REQUEST: overallScore out of range</faultstring></soap:Fault></soap:Body>
</soap:Envelope>"""


class FakeTransport(Transport):
    """Loads the local WSDL normally; answers SOAP POSTs with a canned response (or raises)."""

    def __init__(self, status: int = 200, body: str = GENERATE_OK, exc: Exception | None = None) -> None:
        super().__init__()
        self.status, self.body, self.exc = status, body, exc
        self.posts: list[tuple[str, bytes, dict]] = []

    def post_xml(self, address, envelope, headers):
        self.posts.append((address, etree.tostring(envelope), dict(headers)))
        if self.exc is not None:
            raise self.exc
        response = requests.Response()
        response.status_code = self.status
        response._content = self.body.encode("utf-8")
        response.headers["Content-Type"] = "text/xml; charset=utf-8"
        response.encoding = "utf-8"
        return response


def gateway(transport: FakeTransport) -> SoapReportGateway:
    return SoapReportGateway(Settings(_env_file=None, report_mode="soap", report_wsdl_url=WSDL), transport=transport)


async def test_generate_returns_report_id():
    transport = FakeTransport()
    assert await gateway(transport).generate(BRIEF, PARTIAL) == "r-123"
    address, envelope, headers = transport.posts[0]
    assert address == "http://localhost:8003/soap"
    assert headers["SOAPAction"].strip('"') == f"{NS}/GenerateReport"
    assert b"GenerateReportRequest" in envelope and envelope.count(b"<ns0:section>") == 2


@pytest.mark.parametrize(
    ("transport", "message"),
    [
        (FakeTransport(500, FAULT), "INVALID_REQUEST: overallScore out of range"),
        (FakeTransport(exc=requests.ConnectionError("refused")), "Report Service injoignable"),
        (FakeTransport(exc=requests.ReadTimeout("slow")), "Report Service : délai dépassé"),
        (FakeTransport(200, "<not-soap/>"), "réponse SOAP invalide"),
    ],
)
async def test_generate_errors(transport, message):
    with pytest.raises(ReportGenerationError) as err:
        await gateway(transport).generate(BRIEF, FULL)
    assert str(err.value).startswith(message)


def test_unreachable_wsdl_is_report_error():
    gw = SoapReportGateway(Settings(_env_file=None, report_wsdl_url="http://127.0.0.1:1/soap?wsdl"))
    with pytest.raises(ReportGenerationError, match="injoignable"):
        gw._generate_sync(build_report_request(BRIEF, FULL))


# --------------------------------------------------------------------------- runner integration


class FaultyReport:
    async def generate(self, project, analysis):
        raise ReportGenerationError("INVALID_REQUEST: missing field section[0].summary")


def test_report_error_gives_done_without_report(make_client):
    callback = LoggingCallbackSender()
    client = make_client(report=FaultyReport(), callback=callback)
    result = wait_for(client, client.post("/analyses", json=SAMPLE_BODY).json()["analysis_id"], finished)
    assert result["status"] == "DONE" and result["report_id"] is None
    assert result["error"] == "Rapport non généré : INVALID_REQUEST: missing field section[0].summary"
    assert result["synthesis"] is not None and all(a["status"] == "OK" for a in result["agents"].values())
    sent = callback.sent[-1][1]
    assert (sent.status, sent.report_id, sent.error) == ("DONE", None, result["error"])


# --------------------------------------------------------------------------- real report service


def _report_service_up() -> bool:
    try:
        return httpx.get("http://localhost:8003/health", timeout=1).status_code == 200
    except httpx.HTTPError:
        return False


@pytest.mark.integration
@pytest.mark.skipif(not _report_service_up(), reason="report-service not reachable on localhost:8003")
async def test_real_report_service():
    gw = SoapReportGateway(Settings(_env_file=None, report_mode="soap"))
    analysis = PARTIAL.model_copy(update={"analysis_id": f"it-{datetime.now(UTC).timestamp()}"})
    report_id = await gw.generate(BRIEF, analysis)
    assert report_id
    assert await gw.generate(BRIEF, analysis) == report_id  # idempotent per analysisId
    report = zeep.Client("http://localhost:8003/soap?wsdl").service.GetReport(reportId=report_id)
    content = report.content if isinstance(report.content, bytes) else base64.b64decode(report.content)
    assert content.startswith(b"%PDF") and report.projectId == "p-1"
