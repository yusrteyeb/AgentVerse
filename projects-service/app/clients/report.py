"""Report Service SOAP client (contracts/report.wsdl) and the AnalysisView → GenerateReportRequest mapping."""

import logging
import threading
from collections.abc import Mapping
from typing import Any, Protocol

import requests
from zeep import Client, Transport
from zeep.exceptions import Error as ZeepError
from zeep.exceptions import Fault, TransportError

from app.config import get_settings

log = logging.getLogger(__name__)

AGENT_ORDER = ("financial", "technical", "market", "risk")
REPORT_NOT_FOUND = "REPORT_NOT_FOUND"


# --------------------------------------------------------------------------- errors

class ReportServiceError(Exception):
    """Unexpected answer from the Report Service (e.g. soap:Server fault) → 502."""


class ReportServiceUnavailable(ReportServiceError):
    """Report Service unreachable (connection error, timeout, WSDL not loadable) → 502."""


class ReportNotFound(Exception):
    """soap:Client fault REPORT_NOT_FOUND → 404."""


# --------------------------------------------------------------------------- client

class ReportClient(Protocol):
    def get_report(self, report_id: str) -> tuple[str, bytes]:
        """Return (fileName, PDF bytes)."""

    def generate_report(self, payload: dict) -> str:
        """Call GenerateReport with a GenerateReportRequest dict; return the reportId."""


class SoapReportClient:
    """zeep client built lazily from REPORT_WSDL_URL and cached once the WSDL has loaded."""

    def __init__(self, wsdl_url: str, timeout: float = 10, operation_timeout: float = 30):
        self._wsdl_url = wsdl_url
        self._timeout = timeout
        self._operation_timeout = operation_timeout
        self._client: Client | None = None
        self._lock = threading.Lock()

    def _zeep(self) -> Client:
        with self._lock:
            if self._client is None:
                try:
                    transport = Transport(timeout=self._timeout, operation_timeout=self._operation_timeout)
                    self._client = Client(self._wsdl_url, transport=transport)
                except (requests.exceptions.RequestException, OSError, TransportError) as exc:
                    raise ReportServiceUnavailable(f"WSDL not reachable: {exc.__class__.__name__}") from exc
            return self._client

    def _call(self, operation: str, **kwargs) -> Any:
        try:
            return getattr(self._zeep().service, operation)(**kwargs)
        except Fault as fault:
            if fault.message == REPORT_NOT_FOUND:
                raise ReportNotFound(kwargs.get("reportId")) from None
            raise ReportServiceError(f"{operation} fault: {fault.message}") from None
        except (requests.exceptions.RequestException, OSError, TransportError) as exc:
            raise ReportServiceUnavailable(f"{operation}: {exc.__class__.__name__}") from exc
        except ZeepError as exc:
            raise ReportServiceError(f"{operation}: {exc}") from exc

    def get_report(self, report_id: str) -> tuple[str, bytes]:
        response = self._call("GetReport", reportId=report_id)
        return response.fileName, response.content

    def generate_report(self, payload: dict) -> str:
        return self._call("GenerateReport", **payload).reportId


_clients: dict[str, SoapReportClient] = {}
_clients_lock = threading.Lock()


def get_report_client() -> ReportClient:
    """FastAPI dependency (overridden in tests); one cached client per WSDL URL."""
    url = get_settings().report_wsdl_url
    with _clients_lock:
        if url not in _clients:
            _clients[url] = SoapReportClient(url)
        return _clients[url]


# --------------------------------------------------------------------------- mapping (ARCHITECTURE §5.4)

def _field(project: Any, name: str) -> Any:
    return project[name] if isinstance(project, Mapping) else getattr(project, name)


def build_report_request(project: Any, analysis_view: Mapping) -> dict:
    """AnalysisView (contracts/synthesis.schema.json) + project → GenerateReportRequest (contracts/report.wsdl).

    `project` is a Project row or a ProjectBrief dict (title, description, sector, target_market,
    budget, currency, horizon_months). This is the same mapping the Orchestrator implements (AI-09):

    - analysisId / projectId            ← analysis_view.analysis_id / project_id
    - projectTitle, projectDescription,
      sector, targetMarket, budget,
      currency, horizonMonths           ← project fields
    - overallScore, verdict,
      executiveSummary                  ← synthesis
    - section[]                         ← one per agent with status OK, order financial, technical, market,
                                          risk: agent, score, summary, confidence, finding[] (title, detail,
                                          severity), recommendation[], metric[] (name, value, unit)
    - keyRisk[] / nextStep[] / missingAgent[] ← synthesis.key_risks / next_steps / missing_agents
    """
    synthesis = analysis_view.get("synthesis")
    if not synthesis:
        raise ValueError("analysis has no synthesis; a report needs a DONE analysis")
    agents = analysis_view.get("agents") or {}
    sections = []
    for name in AGENT_ORDER:
        result = agents.get(name) or {}
        if result.get("status") != "OK":
            continue
        sections.append({
            "agent": name,
            "score": int(result["score"]),
            "summary": result.get("summary") or "",
            "confidence": float(result.get("confidence") or 0.0),
            "finding": [
                {"title": f["title"], "detail": f.get("detail") or "", "severity": f["severity"]}
                for f in result.get("findings") or []
            ],
            "recommendation": list(result.get("recommendations") or []),
            "metric": [
                {"name": m["name"], "value": float(m["value"]), "unit": m.get("unit") or ""}
                for m in result.get("metrics") or []
            ],
        })
    return {
        "analysisId": analysis_view["analysis_id"],
        "projectId": analysis_view["project_id"],
        "projectTitle": _field(project, "title"),
        "projectDescription": _field(project, "description"),
        "sector": _field(project, "sector"),
        "targetMarket": _field(project, "target_market"),
        "budget": float(_field(project, "budget")),
        "currency": _field(project, "currency"),
        "horizonMonths": int(_field(project, "horizon_months")),
        "overallScore": int(synthesis["overall_score"]),
        "verdict": synthesis["verdict"],
        "executiveSummary": synthesis.get("executive_summary") or "",
        "section": sections,
        "keyRisk": list(synthesis.get("key_risks") or []),
        "nextStep": list(synthesis.get("next_steps") or []),
        "missingAgent": list(synthesis.get("missing_agents") or []),
    }
