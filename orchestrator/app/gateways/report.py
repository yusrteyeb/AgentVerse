"""Report gateway: ReportGateway.generate(project, view) -> report_id.

`SoapReportGateway` calls the Report Service (contracts/report.wsdl, ARCHITECTURE §5.4) with zeep.
zeep is synchronous, so each call runs in a worker thread (`asyncio.to_thread`).
`MockReportGateway` returns "mock-<uuid>".
"""

from __future__ import annotations

import asyncio
import logging
import threading
import uuid
from typing import Any, Protocol

import requests
import zeep
from zeep.exceptions import Error as ZeepError
from zeep.exceptions import Fault
from zeep.transports import Transport

from ..config import AGENT_NAMES, Settings
from ..schemas import AgentStatus, AnalysisView, ProjectBrief

logger = logging.getLogger(__name__)

WSDL_TIMEOUT_S = 10  # loading the WSDL
OPERATION_TIMEOUT_S = 60  # GenerateReport (renders the PDF)
MAX_REASON_LEN = 200


class ReportGenerationError(Exception):
    """The report could not be generated. The message is a short reason, safe to show."""


class ReportGateway(Protocol):
    async def generate(self, project: ProjectBrief, view: AnalysisView) -> str:
        """Generate the PDF report and return its reportId. Raise ReportGenerationError on failure."""
        ...


def build_report_request(project: ProjectBrief, view: AnalysisView) -> dict[str, Any]:
    """GenerateReportRequest payload (XSD element names), from the brief and the finished analysis."""
    if view.synthesis is None:
        raise ValueError("a report needs a synthesis")
    synthesis = view.synthesis
    sections = []
    for name in AGENT_NAMES:  # order financial, technical, market, risk
        result = getattr(view.agents, name)
        if result.status is not AgentStatus.OK or result.score is None:
            continue
        sections.append({
            "agent": name,
            "score": result.score,
            "summary": result.summary or "",
            "confidence": result.confidence if result.confidence is not None else 0.0,
            "finding": [{"title": f.title, "detail": f.detail, "severity": f.severity.value} for f in result.findings],
            "recommendation": list(result.recommendations),
            "metric": [{"name": m.name, "value": m.value, "unit": m.unit} for m in result.metrics],
        })
    return {
        "analysisId": view.analysis_id,
        "projectId": view.project_id,
        "projectTitle": project.title,
        "projectDescription": project.description,
        "sector": project.sector,
        "targetMarket": project.target_market,
        "budget": project.budget,
        "currency": project.currency,
        "horizonMonths": project.horizon_months,
        "overallScore": synthesis.overall_score,
        "verdict": synthesis.verdict.value,
        "executiveSummary": synthesis.executive_summary,
        "section": sections,
        "keyRisk": list(synthesis.key_risks),
        "nextStep": list(synthesis.next_steps),
        "missingAgent": list(synthesis.missing_agents),
    }


class SoapReportGateway:
    def __init__(self, settings: Settings, transport: Transport | None = None) -> None:
        self.wsdl_url = settings.report_wsdl_url
        self._transport = transport
        self._client: zeep.Client | None = None
        self._lock = threading.Lock()

    def _get_client(self) -> zeep.Client:
        with self._lock:  # built lazily, once, from the worker thread
            if self._client is None:
                transport = self._transport or Transport(timeout=WSDL_TIMEOUT_S, operation_timeout=OPERATION_TIMEOUT_S)
                self._client = zeep.Client(self.wsdl_url, transport=transport)
            return self._client

    def _generate_sync(self, payload: dict[str, Any]) -> str:
        try:
            response = self._get_client().service.GenerateReport(**payload)
        except Fault as exc:
            raise ReportGenerationError(f"{exc.message}"[:MAX_REASON_LEN]) from exc
        except requests.exceptions.Timeout as exc:
            raise ReportGenerationError("Report Service : délai dépassé") from exc
        except requests.exceptions.RequestException as exc:
            raise ReportGenerationError("Report Service injoignable") from exc
        except (ZeepError, ValueError, TypeError) as exc:
            raise ReportGenerationError(f"réponse SOAP invalide ({type(exc).__name__})") from exc
        report_id = getattr(response, "reportId", None)
        if not report_id:
            raise ReportGenerationError("réponse SOAP sans reportId")
        return str(report_id)

    async def generate(self, project: ProjectBrief, view: AnalysisView) -> str:
        payload = build_report_request(project, view)
        report_id = await asyncio.to_thread(self._generate_sync, payload)
        logger.info("report generated analysis_id=%s report_id=%s sections=%d",
                    view.analysis_id, report_id, len(payload["section"]))
        return report_id


class MockReportGateway:
    async def generate(self, project: ProjectBrief, view: AnalysisView) -> str:
        report_id = f"mock-{uuid.uuid4()}"
        logger.info("mock report %s for analysis %s", report_id, view.analysis_id)
        return report_id


def get_report_gateway(settings: Settings) -> ReportGateway:
    if settings.report_mode == "soap":
        return SoapReportGateway(settings)
    return MockReportGateway()
