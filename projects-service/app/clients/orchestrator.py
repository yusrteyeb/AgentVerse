"""Orchestrator client: real HTTP (contracts/orchestrator.openapi.yaml) or in-memory mock.

Selected by ORCHESTRATOR_MODE (docs/ARCHITECTURE.md §7) through `get_orchestrator_client()`.
"""

import asyncio
import logging
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

import anyio.from_thread
import httpx

from app.clients import mock_analysis
from app.clients.report import ReportClient, ReportServiceUnavailable, build_report_request, get_report_client
from app.config import Settings, get_settings

log = logging.getLogger(__name__)


# --------------------------------------------------------------------------- errors

class OrchestratorError(Exception):
    """Unexpected answer from the Orchestrator (mapped to 502)."""


class OrchestratorUnavailable(OrchestratorError):
    """Connection error, timeout or 5xx."""


class AnalysisNotFound(Exception):
    """The Orchestrator does not know this analysis_id (404)."""


# --------------------------------------------------------------------------- protocol

class OrchestratorClient(Protocol):
    def start_analysis(self, project_id: str, brief: dict, callback_url: str) -> str:
        """Start an analysis and return its analysis_id."""

    def get_analysis(self, analysis_id: str) -> dict:
        """Return the AnalysisView (contracts/synthesis.schema.json)."""


# --------------------------------------------------------------------------- HTTP

class HttpOrchestratorClient:
    def __init__(self, base_url: str, timeout: float = 10.0, transport: httpx.BaseTransport | None = None):
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._transport = transport

    def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            with httpx.Client(base_url=self._base_url, timeout=self._timeout, transport=self._transport) as http:
                response = http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:  # connection refused, timeout, protocol error...
            raise OrchestratorUnavailable(f"Orchestrator unreachable: {exc.__class__.__name__}") from exc
        if response.status_code >= 500:
            raise OrchestratorUnavailable(f"Orchestrator error {response.status_code}")
        return response

    def start_analysis(self, project_id: str, brief: dict, callback_url: str) -> str:
        body = {"project_id": project_id, "callback_url": callback_url, "project": brief}
        response = self._request("POST", "/analyses", json=body)
        if response.status_code not in (200, 201, 202):
            raise OrchestratorError(f"Unexpected status {response.status_code} from POST /analyses")
        try:
            return str(response.json()["analysis_id"])
        except (ValueError, KeyError, TypeError) as exc:
            raise OrchestratorError("Invalid response from POST /analyses") from exc

    def get_analysis(self, analysis_id: str) -> dict:
        response = self._request("GET", f"/analyses/{analysis_id}")
        if response.status_code == 404:
            raise AnalysisNotFound(analysis_id)
        if response.status_code != 200:
            raise OrchestratorError(f"Unexpected status {response.status_code} from GET /analyses/{{id}}")
        try:
            return response.json()
        except ValueError as exc:
            raise OrchestratorError("Invalid JSON from GET /analyses/{id}") from exc


# --------------------------------------------------------------------------- mock

# Timeline (seconds after start): PENDING until 1.0, RUNNING with one agent OK every 1.5 s
# (financial 2.0, technical 3.5, market 5.0, risk 6.5), DONE at 7.0.
PENDING_UNTIL_S = 1.0
FIRST_AGENT_S = 2.0
AGENT_STEP_S = 1.5
DONE_AT_S = 7.0


def agent_done_at(index: int) -> float:
    return FIRST_AGENT_S + AGENT_STEP_S * index


REPORT_UNAVAILABLE_ERROR = "Rapport non généré : service de rapports indisponible"

# Called with (project_id, AnalysisCallback payload dict) when a mock analysis finishes.
CompletionHandler = Callable[[str, dict], None]


@dataclass
class _MockRun:
    analysis_id: str
    project_id: str
    brief: dict
    callback_url: str
    started: float                       # clock() value
    created_at: datetime                 # wall-clock time, for the view
    final_agents: dict[str, dict] = field(default_factory=dict)
    # Set once, after 7 s, by whoever comes first (background task or GET): synthesis + report outcome.
    outcome: dict | None = None
    finalize_lock: threading.Lock = field(default_factory=threading.Lock)


class MockOrchestratorClient:
    """In-memory fake orchestrator whose analyses progress with time.

    `clock` is injectable (monotonic seconds) so tests can move time forward. When
    `on_complete` is set, a background task delivers the callback in-process after
    `callback_delay_s` (default: when the analysis reaches DONE).

    Like the real orchestrator, an analysis becomes DONE only after the report step: at 7 s the
    run is finalised once (synthesis + SOAP GenerateReport through `report_client`, if any). Until
    that has happened the view stays RUNNING. Without a report client, `report_id` stays null.
    """

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        on_complete: CompletionHandler | None = None,
        callback_delay_s: float = DONE_AT_S,
        report_client: ReportClient | None = None,
    ):
        self._clock = clock
        self._on_complete = on_complete
        self._callback_delay_s = callback_delay_s
        self._report_client = report_client
        self._runs: dict[str, _MockRun] = {}
        self._lock = threading.Lock()
        self._tasks: set[asyncio.Task] = set()

    # -- protocol

    def start_analysis(self, project_id: str, brief: dict, callback_url: str) -> str:
        analysis_id = str(uuid.uuid4())
        run = _MockRun(
            analysis_id=analysis_id,
            project_id=project_id,
            brief=dict(brief),
            callback_url=callback_url,
            started=self._clock(),
            created_at=datetime.now(UTC),
        )
        run.final_agents = {
            name: mock_analysis.ok_result(name, run.brief, duration_ms=int(agent_done_at(i) * 1000) - 300)
            for i, name in enumerate(mock_analysis.AGENTS)
        }
        with self._lock:
            self._runs[analysis_id] = run
        log.info("Mock analysis %s started for project %s", analysis_id, project_id)
        if self._on_complete is not None:
            self._schedule_completion(run)
        return analysis_id

    def get_analysis(self, analysis_id: str) -> dict:
        with self._lock:
            run = self._runs.get(analysis_id)
        if run is None:
            raise AnalysisNotFound(analysis_id)
        return self._view(run, self._clock() - run.started)

    # -- view

    def _view(self, run: _MockRun, elapsed: float) -> dict[str, Any]:
        agents = {
            name: run.final_agents[name] if elapsed >= agent_done_at(i) else mock_analysis.pending_result(name)
            for i, name in enumerate(mock_analysis.AGENTS)
        }
        synthesis = report_id = error = None
        if elapsed < PENDING_UNTIL_S:
            status, last_change = "PENDING", 0.0
        elif elapsed < DONE_AT_S:
            done = [agent_done_at(i) for i in range(len(agents)) if elapsed >= agent_done_at(i)]
            status, last_change = "RUNNING", max(done, default=PENDING_UNTIL_S)
        else:
            outcome = self._finalize(run)
            synthesis, report_id, error = outcome["synthesis"], outcome["report_id"], outcome["error"]
            status, last_change = ("DONE" if synthesis else "FAILED"), DONE_AT_S
        return {
            "analysis_id": run.analysis_id,
            "project_id": run.project_id,
            "status": status,
            "created_at": run.created_at.isoformat(),
            "updated_at": (run.created_at + timedelta(seconds=last_change)).isoformat(),
            "agents": agents,
            "synthesis": synthesis,
            "report_id": report_id,
            "error": error,
        }

    # -- finalisation: synthesis + report (once per run)

    def _finalize(self, run: _MockRun) -> dict:
        with run.finalize_lock:
            if run.outcome is None:
                synthesis = mock_analysis.compute_synthesis(run.final_agents, run.brief)
                report_id = error = None
                if synthesis is None:
                    error = "Moins de 3 agents ont répondu avec succès."
                elif self._report_client is not None:
                    report_id, error = self._generate_report(run, synthesis)
                run.outcome = {"synthesis": synthesis, "report_id": report_id, "error": error}
            return run.outcome

    def _generate_report(self, run: _MockRun, synthesis: dict) -> tuple[str | None, str | None]:
        view = {"analysis_id": run.analysis_id, "project_id": run.project_id,
                "agents": run.final_agents, "synthesis": synthesis}
        try:
            report_id = self._report_client.generate_report(build_report_request(run.brief, view))
            log.info("Mock analysis %s: report %s generated", run.analysis_id, report_id)
            return report_id, None
        except ReportServiceUnavailable as exc:
            log.warning("Mock analysis %s: report not generated (%s)", run.analysis_id, exc)
            return None, REPORT_UNAVAILABLE_ERROR
        except Exception as exc:  # a report failure never fails the analysis (ARCHITECTURE §5.2)
            log.warning("Mock analysis %s: report not generated (%s)", run.analysis_id, exc)
            return None, f"Rapport non généré : {exc}"

    def final_callback(self, analysis_id: str) -> dict:
        """AnalysisCallback payload of a finished analysis (contracts/projects.openapi.yaml)."""
        with self._lock:
            run = self._runs[analysis_id]
        view = self._view(run, DONE_AT_S)
        synthesis = view["synthesis"] or {}
        return {
            "analysis_id": analysis_id,
            "status": view["status"],
            "overall_score": synthesis.get("overall_score"),
            "verdict": synthesis.get("verdict"),
            "report_id": view["report_id"],
            "error": view["error"],
        }

    # -- in-process callback

    async def _complete_later(self, run: _MockRun) -> None:
        await asyncio.sleep(self._callback_delay_s)
        try:
            # final_callback may call the Report Service (blocking SOAP): keep it off the event loop.
            payload = await asyncio.to_thread(self.final_callback, run.analysis_id)
            await asyncio.to_thread(self._on_complete, run.project_id, payload)
            log.info("Mock analysis %s finished: %s", run.analysis_id, payload["status"])
        except Exception:  # a callback failure never breaks the service
            log.exception("Mock callback failed for analysis %s", run.analysis_id)

    def _spawn(self, run: _MockRun) -> None:
        task = asyncio.get_running_loop().create_task(self._complete_later(run))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _schedule_completion(self, run: _MockRun) -> None:
        try:
            asyncio.get_running_loop()
            self._spawn(run)  # called from async code
            return
        except RuntimeError:
            pass
        try:
            anyio.from_thread.run_sync(self._spawn, run)  # sync endpoint running in AnyIO's threadpool
        except RuntimeError:
            # No event loop at all (plain script): run the coroutine in its own thread.
            threading.Thread(target=asyncio.run, args=(self._complete_later(run),), daemon=True).start()


# --------------------------------------------------------------------------- selection

_mock_singleton: MockOrchestratorClient | None = None
_mock_lock = threading.Lock()


def get_mock_orchestrator() -> MockOrchestratorClient:
    """Process-wide mock; its callback updates the project through the same service as PATCH."""
    global _mock_singleton
    with _mock_lock:
        if _mock_singleton is None:
            from app.db import SessionLocal
            from app.services.analysis import make_in_process_callback

            _mock_singleton = MockOrchestratorClient(
                on_complete=make_in_process_callback(SessionLocal),
                report_client=get_report_client(),  # real SOAP GenerateReport when report-service is up
            )
        return _mock_singleton


def build_orchestrator_client(settings: Settings) -> OrchestratorClient:
    if settings.orchestrator_mode == "http":
        return HttpOrchestratorClient(settings.orchestrator_url)
    return get_mock_orchestrator()


def get_orchestrator_client() -> OrchestratorClient:
    """FastAPI dependency."""
    return build_orchestrator_client(get_settings())
