"""End-to-end SOAP tests through a zeep client built from the served WSDL."""

import base64
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from zeep import xsd
from zeep.exceptions import Fault


def section(agent: str, score: int) -> dict:
    return {
        "agent": agent,
        "score": score,
        "summary": f"Synthèse de l'agent {agent} : situation « correcte ».",
        "confidence": 0.8,
        "finding": [
            {"title": "Trésorerie tendue", "detail": "Les charges fixes sont élevées.", "severity": "HIGH"},
            {"title": "Concurrence", "detail": "Douze concurrents directs.", "severity": "MEDIUM"},
        ],
        "recommendation": ["Constituer une réserve de trésorerie.", "Tester le prix."],
        "metric": [
            {"name": "break_even_months", "value": 18, "unit": "months"},
            {"name": "roi_3y", "value": 42.5, "unit": "%"},
        ],
    }


def generate_request(analysis_id: str, project_id: str, **overrides) -> dict:
    request = {
        "analysisId": analysis_id,
        "projectId": project_id,
        "projectTitle": "Épicerie en ligne à Sfax !",
        "projectDescription": "Une épicerie en ligne livrant les quartiers de Sfax en moins de deux heures.",
        "sector": "E-commerce",
        "targetMarket": "Ménages sfaxiens",
        "budget": 80000.0,
        "currency": "TND",
        "horizonMonths": 18,
        "overallScore": 64,
        "verdict": "GO_WITH_CONDITIONS",
        "executiveSummary": "Le projet est favorable sous conditions.",
        "section": [section("financial", 60), section("risk", 55)],
        "keyRisk": ["Trésorerie tendue", "Concurrence"],
        "nextStep": ["Constituer une réserve de trésorerie."],
        "missingAgent": ["market"],
    }
    request.update(overrides)
    return request


def test_generate_get_list_and_idempotency(soap_client):
    service = soap_client.service
    analysis_id, project_id = str(uuid.uuid4()), str(uuid.uuid4())

    generated = service.GenerateReport(**generate_request(analysis_id, project_id))
    uuid.UUID(generated.reportId)
    today = datetime.now(UTC).strftime("%Y%m%d")
    assert generated.fileName == f"agentverse-epicerie-en-ligne-a-sfax-{today}.pdf"
    assert generated.sizeBytes > 500
    assert generated.createdAt.tzinfo is not None

    report = service.GetReport(reportId=generated.reportId)
    assert report.reportId == generated.reportId
    assert report.projectId == project_id
    assert report.fileName == generated.fileName
    assert report.content.startswith(b"%PDF")
    assert len(report.content) == generated.sizeBytes

    listed = service.ListReports(projectId=project_id)
    assert len(listed) == 1
    assert listed[0].reportId == generated.reportId
    assert listed[0].analysisId == analysis_id
    assert listed[0].sizeBytes == generated.sizeBytes

    again = service.GenerateReport(**generate_request(analysis_id, project_id, overallScore=81, verdict="GO"))
    assert again.reportId == generated.reportId
    assert again.createdAt >= generated.createdAt
    assert len(service.ListReports(projectId=project_id)) == 1


def test_file_is_stored_under_report_id(soap_client, live_server):
    generated = soap_client.service.GenerateReport(**generate_request(str(uuid.uuid4()), str(uuid.uuid4())))
    path = Path(live_server.settings.reports_dir) / f"{generated.reportId}.pdf"
    assert path.read_bytes().startswith(b"%PDF")


def test_list_reports_unknown_project_is_empty(soap_client):
    assert soap_client.service.ListReports(projectId=str(uuid.uuid4())) == []


def test_list_reports_several_analyses(soap_client):
    project_id = str(uuid.uuid4())
    ids = {soap_client.service.GenerateReport(**generate_request(str(uuid.uuid4()), project_id)).reportId
           for _ in range(2)}
    assert {r.reportId for r in soap_client.service.ListReports(projectId=project_id)} == ids


def test_unknown_report_id_is_report_not_found(soap_client):
    with pytest.raises(Fault) as excinfo:
        soap_client.service.GetReport(reportId=str(uuid.uuid4()))
    assert excinfo.value.message == "REPORT_NOT_FOUND"
    assert excinfo.value.code.endswith("Client")


def test_missing_required_field_is_invalid_request(soap_client):
    with pytest.raises(Fault) as excinfo:
        soap_client.service.GenerateReport(**generate_request(str(uuid.uuid4()), str(uuid.uuid4()),
                                                              projectTitle=xsd.SkipValue))
    assert excinfo.value.message == "INVALID_REQUEST: missing field projectTitle"
    assert excinfo.value.code.endswith("Client")


@pytest.mark.parametrize(
    "overrides,reason",
    [
        ({"analysisId": "  "}, "analysisId must not be empty"),
        ({"overallScore": 101}, "overallScore must be between 0 and 100"),
        ({"verdict": "MAYBE"}, "verdict must be GO, GO_WITH_CONDITIONS or NO_GO"),
        ({"budget": -1.0}, "budget must be >= 0"),
    ],
)
def test_semantic_validation(soap_client, overrides, reason):
    with pytest.raises(Fault) as excinfo:
        soap_client.service.GenerateReport(**generate_request(str(uuid.uuid4()), str(uuid.uuid4()), **overrides))
    assert excinfo.value.message == f"INVALID_REQUEST: {reason}"


def test_nested_missing_field_reports_path(soap_client):
    broken = section("financial", 60)
    broken["metric"][1]["unit"] = xsd.SkipValue
    with pytest.raises(Fault) as excinfo:
        soap_client.service.GenerateReport(**generate_request(str(uuid.uuid4()), str(uuid.uuid4()), section=[broken]))
    assert excinfo.value.message == "INVALID_REQUEST: missing field section[0].metric[1].unit"


def test_content_is_base64_on_the_wire(soap_client, live_server):
    import httpx

    generated = soap_client.service.GenerateReport(**generate_request(str(uuid.uuid4()), str(uuid.uuid4())))
    body = (
        '<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/" '
        'xmlns:tns="http://agentverse.local/report/v1"><soap:Body>'
        f"<tns:GetReportRequest><tns:reportId>{generated.reportId}</tns:reportId></tns:GetReportRequest>"
        "</soap:Body></soap:Envelope>"
    )
    response = httpx.post(live_server.soap_url, content=body.encode(), headers={
        "Content-Type": "text/xml; charset=utf-8",
        "SOAPAction": '"http://agentverse.local/report/v1/GetReport"',
    })
    assert response.status_code == 200
    content = re.search(rb"<tns:content>([^<]+)</tns:content>", response.content).group(1)
    assert base64.b64decode(content).startswith(b"%PDF")
