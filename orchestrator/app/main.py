"""FastAPI app implementing contracts/orchestrator.openapi.yaml (port 8002)."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Request, status

from .config import Settings, get_settings
from .gateways import (
    AgentsGateway,
    CallbackSender,
    ReportGateway,
    get_agents_gateway,
    get_callback_sender,
    get_report_gateway,
)
from .llm import get_summarizer
from .runner import AnalysisRunner
from .schemas import AgentsHealth, AnalysisAccepted, AnalysisCreate, AnalysisList, AnalysisView, Health
from .store import AnalysisNotFound, AnalysisStore
from .synthesis import Summarizer

logger = logging.getLogger("app")


def create_app(
    settings: Settings | None = None,
    agents: AgentsGateway | None = None,
    report: ReportGateway | None = None,
    callback: CallbackSender | None = None,
    summarizer: Summarizer | None = None,
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store = AnalysisStore(settings.orch_db)
        recovered = store.recover_interrupted()
        if recovered:
            logger.warning("marked %d interrupted analysis(es) as FAILED; sending their callbacks", len(recovered))
        app.state.store = store
        app.state.runner = AnalysisRunner(
            store,
            agents or get_agents_gateway(settings),
            report or get_report_gateway(settings),
            callback or get_callback_sender(settings),
            settings,
            summarizer or get_summarizer(settings),
        )
        app.state.runner.schedule_recovered(recovered)
        logger.info("orchestrator ready (agents=%s, report=%s, db=%s)", settings.agents_mode, settings.report_mode, settings.orch_db)
        yield
        await app.state.runner.shutdown()
        await app.state.runner.agents.close()
        store.close()

    app = FastAPI(
        title="AgentVerse Orchestrator",
        version="1.0.0",
        description="Runs the four agents in parallel, synthesises their results and requests the PDF report.",
        lifespan=lifespan,
    )

    @app.get("/health", response_model=Health, tags=["health"], operation_id="getHealth")
    async def health(request: Request) -> Health:
        agents_status = await request.app.state.runner.agents.health()
        return Health(agents=AgentsHealth(**agents_status))

    @app.post(
        "/analyses",
        response_model=AnalysisAccepted,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["analyses"],
        operation_id="createAnalysis",
    )
    async def create_analysis(body: AnalysisCreate, request: Request) -> AnalysisAccepted:
        analysis_id = request.app.state.store.create(body.project_id, body.project, body.callback_url)
        request.app.state.runner.schedule(analysis_id)
        logger.info("analysis %s accepted for project %s", analysis_id, body.project_id)
        return AnalysisAccepted(analysis_id=analysis_id)

    @app.get("/analyses", response_model=AnalysisList, tags=["analyses"], operation_id="listAnalyses")
    async def list_analyses(request: Request, project_id: str | None = Query(default=None)) -> AnalysisList:
        return AnalysisList(items=request.app.state.store.list_analyses(project_id))

    @app.get(
        "/analyses/{analysis_id}",
        response_model=AnalysisView,
        tags=["analyses"],
        operation_id="getAnalysis",
        responses={404: {"description": "Analysis not found"}},
    )
    async def get_analysis(analysis_id: str, request: Request) -> AnalysisView:
        try:
            return request.app.state.store.get(analysis_id)
        except AnalysisNotFound:
            raise HTTPException(status_code=404, detail="Analysis not found") from None

    return app


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
app = create_app()
