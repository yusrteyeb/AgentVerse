"""One function per WSDL operation + the dispatch table."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app import pdf
from app.soap import envelope as env
from app.soap.envelope import REPORT_NOT_FOUND, Field, SoapFault, client_fault
from app.storage import ReportStorage

log = logging.getLogger(__name__)

VERDICTS = {"GO", "GO_WITH_CONDITIONS", "NO_GO"}


def _require_text(data: dict, *names: str) -> None:
    for name in names:
        if not str(data.get(name, "")).strip():
            raise client_fault(f"{name} must not be empty")


def generate_report(data: dict[str, Any], storage: ReportStorage) -> dict[str, Any]:
    _require_text(data, "analysisId", "projectId", "projectTitle")
    if not 0 <= data["overallScore"] <= 100:
        raise client_fault("overallScore must be between 0 and 100")
    if data["verdict"] not in VERDICTS:
        raise client_fault("verdict must be GO, GO_WITH_CONDITIONS or NO_GO")
    if data["budget"] < 0:
        raise client_fault("budget must be >= 0")

    content = pdf.render_report(data)
    record = storage.save(data["analysisId"], data["projectId"], data["projectTitle"], content)
    log.info("GenerateReport analysis=%s -> report=%s (%d bytes)", record.analysis_id, record.report_id, record.size_bytes)
    return {
        "reportId": record.report_id,
        "fileName": record.file_name,
        "sizeBytes": record.size_bytes,
        "createdAt": record.created_at,
    }


def get_report(data: dict[str, Any], storage: ReportStorage) -> dict[str, Any]:
    _require_text(data, "reportId")
    record = storage.get(data["reportId"].strip())
    content = storage.read_pdf(record) if record else None
    if record is None or content is None:
        if record is not None:
            log.warning("Report %s is in the database but its file %s is missing", record.report_id, record.path)
        raise SoapFault("Client", REPORT_NOT_FOUND)
    return {
        "reportId": record.report_id,
        "projectId": record.project_id,
        "fileName": record.file_name,
        "content": content,
        "createdAt": record.created_at,
    }


def list_reports(data: dict[str, Any], storage: ReportStorage) -> dict[str, Any]:
    _require_text(data, "projectId")
    return {
        "report": [
            {
                "reportId": r.report_id,
                "analysisId": r.analysis_id,
                "fileName": r.file_name,
                "sizeBytes": r.size_bytes,
                "createdAt": r.created_at,
            }
            for r in storage.list_for_project(data["projectId"].strip())
        ]
    }


@dataclass(frozen=True)
class Operation:
    name: str
    request_fields: tuple[Field, ...]
    response_element: str
    response_fields: tuple[Field, ...]
    handler: Callable[[dict[str, Any], ReportStorage], dict[str, Any]]


# Keyed by the local name of the first child of soap:Body.
OPERATIONS: dict[str, Operation] = {
    "GenerateReportRequest": Operation(
        "GenerateReport", env.GENERATE_REPORT_REQUEST, "GenerateReportResponse", env.GENERATE_REPORT_RESPONSE,
        generate_report,
    ),
    "GetReportRequest": Operation(
        "GetReport", env.GET_REPORT_REQUEST, "GetReportResponse", env.GET_REPORT_RESPONSE, get_report,
    ),
    "ListReportsRequest": Operation(
        "ListReports", env.LIST_REPORTS_REQUEST, "ListReportsResponse", env.LIST_REPORTS_RESPONSE, list_reports,
    ),
}


def dispatch(body: bytes, storage: ReportStorage) -> bytes:
    """Full SOAP request -> SOAP response bytes. Raises SoapFault."""
    request = env.parse_envelope(body)
    name = env.local_name(request)
    operation = OPERATIONS.get(name)
    if operation is None or env.etree.QName(request).namespace != env.TNS:
        raise client_fault(f"unknown operation {name}")
    data = env.parse_fields(request, operation.request_fields)
    result = operation.handler(data, storage)
    return env.build_response(operation.response_element, result, operation.response_fields)
