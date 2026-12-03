"""Analysis endpoints: trigger, proxied view, internal callback (contracts/projects.openapi.yaml)."""

import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Security, status
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from sqlalchemy.orm import Session

from app.clients.orchestrator import (
    AnalysisNotFound,
    OrchestratorClient,
    OrchestratorError,
    get_orchestrator_client,
)
from app.config import Settings, get_settings
from app.db import get_db
from app.models import Project
from app.routers.projects import BEING_ANALYZED, get_project_or_404
from app.schemas import AnalysisCallback, AnalyzeAccepted, ProjectOut
from app.services import analysis as service

router = APIRouter(prefix="/projects", tags=["analysis"])

DbSession = Annotated[Session, Depends(get_db)]
Orchestrator = Annotated[OrchestratorClient, Depends(get_orchestrator_client)]
AppSettings = Annotated[Settings, Depends(get_settings)]

ORCHESTRATOR_DOWN = "Orchestrator unavailable"

internal_token_header = APIKeyHeader(name="X-Internal-Token", scheme_name="internalToken", auto_error=False)


def require_internal_token(
    settings: AppSettings,
    token: Annotated[str | None, Security(internal_token_header)] = None,
) -> None:
    expected = settings.internal_token.encode("utf-8")
    if token is None or not secrets.compare_digest(token.encode("utf-8"), expected):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid internal token")


@router.post(
    "/{id}/analyze",
    response_model=AnalyzeAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="analyzeProject",
)
def analyze_project(id: str, db: DbSession, client: Orchestrator, settings: AppSettings) -> AnalyzeAccepted:
    project = get_project_or_404(db, id)
    try:
        project = service.start_analysis(db, project, client, settings)
    except service.ProjectBusy:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=BEING_ANALYZED) from None
    except OrchestratorError:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=ORCHESTRATOR_DOWN) from None
    return AnalyzeAccepted(project_id=project.id, analysis_id=project.analysis_id)


@router.get(
    "/{id}/analysis",
    operation_id="getProjectAnalysis",
    responses={200: {"description": "AnalysisView, proxied as-is from the Orchestrator"}},
)
def get_project_analysis(id: str, db: DbSession, client: Orchestrator) -> JSONResponse:
    project = get_project_or_404(db, id)
    if not project.analysis_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No analysis for this project")
    try:
        view = client.get_analysis(project.analysis_id)
    except AnalysisNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found") from None
    except OrchestratorError:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=ORCHESTRATOR_DOWN) from None
    service.reconcile_from_view(db, project, view)  # self-heal a lost callback; the view is returned as-is
    return JSONResponse(content=view)


@router.patch(
    "/{id}/analysis",
    response_model=ProjectOut,
    operation_id="analysisCallback",
    dependencies=[Depends(require_internal_token)],
)
def analysis_callback(id: str, payload: AnalysisCallback, db: DbSession) -> Project:
    project = get_project_or_404(db, id)
    try:
        return service.apply_callback(db, project, payload)
    except service.StaleAnalysis:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="analysis_id is not the project's current analysis"
        ) from None
