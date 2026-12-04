"""Analysis lifecycle of a project: start on the Orchestrator, apply its callback."""

import logging
from collections.abc import Callable

from pydantic import ValidationError
from sqlalchemy.orm import Session, sessionmaker

from app.clients.orchestrator import OrchestratorClient
from app.config import Settings
from app.models import Project, ProjectStatus, utcnow
from app.schemas import AnalysisCallback

log = logging.getLogger(__name__)

BRIEF_FIELDS = (
    "title", "description", "sector", "target_market", "budget", "currency", "horizon_months", "assumptions",
)


class ProjectBusy(Exception):
    """The project is ANALYZING (→ 409)."""


class StaleAnalysis(Exception):
    """Callback for an analysis that is not the project's current one (→ 409)."""


def build_brief(project: Project) -> dict:
    """ProjectBrief (docs/ARCHITECTURE.md §4)."""
    return {name: getattr(project, name) for name in BRIEF_FIELDS}


def callback_url(settings: Settings, project_id: str) -> str:
    return f"{settings.callback_base_url.rstrip('/')}/projects/{project_id}/analysis"


def start_analysis(db: Session, project: Project, client: OrchestratorClient, settings: Settings) -> Project:
    """Ask the Orchestrator for a new analysis.

    Raises ProjectBusy, or the client's OrchestratorError / OrchestratorUnavailable; in those
    cases the project is left unchanged.
    """
    if project.status == ProjectStatus.ANALYZING:
        raise ProjectBusy(project.id)

    analysis_id = client.start_analysis(project.id, build_brief(project), callback_url(settings, project.id))

    project.status = ProjectStatus.ANALYZING.value
    project.analysis_id = analysis_id
    project.report_id = None
    project.overall_score = None
    project.verdict = None
    project.last_error = None
    project.updated_at = utcnow()
    db.commit()
    db.refresh(project)
    log.info("Project %s: analysis %s started", project.id, analysis_id)
    return project


def apply_callback(db: Session, project: Project, payload: AnalysisCallback) -> Project:
    """Record the outcome sent by the Orchestrator. Raises StaleAnalysis for an old analysis_id."""
    if payload.analysis_id != project.analysis_id:
        raise StaleAnalysis(payload.analysis_id)

    project.status = payload.status
    project.overall_score = payload.overall_score
    project.verdict = payload.verdict.value if payload.verdict else None
    project.report_id = payload.report_id
    project.last_error = payload.error
    project.updated_at = utcnow()
    db.commit()
    db.refresh(project)
    log.info("Project %s: analysis %s -> %s (score=%s, verdict=%s)",
             project.id, payload.analysis_id, payload.status, payload.overall_score, project.verdict)
    return project


TERMINAL_STATUSES = {"DONE", "FAILED"}


def reconcile_from_view(db: Session, project: Project, view: dict) -> bool:
    """Apply a finished analysis whose callback never arrived. Returns True when the project changed.

    The Orchestrator reports the outcome through the callback (PATCH /projects/{id}/analysis). If that
    callback is lost (e.g. the orchestrator restarted mid-analysis, or all its retries failed), the project
    would stay ANALYZING forever: no relaunch, no edit, no delete. The UI polls GET /projects/{id}/analysis,
    so when the proxied view shows the project's *current* analysis as DONE/FAILED while the project is
    still ANALYZING, we apply that outcome through the same path as the callback.
    """
    if project.status != ProjectStatus.ANALYZING or not isinstance(view, dict):
        return False
    if view.get("analysis_id") != project.analysis_id or view.get("status") not in TERMINAL_STATUSES:
        return False
    synthesis = view.get("synthesis") or {}
    try:
        payload = AnalysisCallback(
            analysis_id=view["analysis_id"],
            status=view["status"],
            overall_score=synthesis.get("overall_score"),
            verdict=synthesis.get("verdict"),
            report_id=view.get("report_id"),
            error=view.get("error"),
        )
    except ValidationError:
        log.warning("Project %s: cannot reconcile from an invalid analysis view", project.id)
        return False
    log.warning("Project %s: no callback received for finished analysis %s (%s); applying it from the view",
                project.id, payload.analysis_id, payload.status)
    apply_callback(db, project, payload)
    return True


def make_in_process_callback(session_factory: sessionmaker) -> Callable[[str, dict], None]:
    """Callback used by the mock orchestrator: same service function as PATCH /projects/{id}/analysis."""

    def deliver(project_id: str, payload: dict) -> None:
        with session_factory() as db:
            project = db.get(Project, project_id)
            if project is None:
                log.warning("Mock callback: project %s no longer exists", project_id)
                return
            try:
                apply_callback(db, project, AnalysisCallback.model_validate(payload))
            except StaleAnalysis:
                log.warning("Mock callback ignored: analysis %s is not current for project %s",
                            payload.get("analysis_id"), project_id)

    return deliver
