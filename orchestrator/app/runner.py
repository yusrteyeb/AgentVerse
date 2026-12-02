"""Analysis pipeline: RUNNING -> 4 agents concurrently -> synthesis -> report -> DONE -> callback.

Each stage is its own method so one stage can be replaced without touching the others:
agents (gateway: mock or gRPC), synthesis (§6 rules + executive summary, app/synthesis.py),
report (gateway), callback (sender).
"""

from __future__ import annotations

import asyncio
import logging
import time

from .config import AGENT_NAMES, Settings
from .gateways import AgentsGateway, CallbackSender, ReportGateway, ReportGenerationError
from .schemas import AgentResult, AgentStatus, AnalysisCallback, AnalysisStatus, ProjectBrief, Synthesis
from .store import AnalysisStore
from .synthesis import Summarizer, build_synthesis

logger = logging.getLogger(__name__)

MAX_ERROR_LEN = 300
CANCELLED_ERROR = "Analyse annulée (arrêt du service)"
# On shutdown, the FAILED callback gets this long (first attempt + the 1 s / 2 s retries) before the task ends.
SHUTDOWN_CALLBACK_TIMEOUT_S = 5.0


class AnalysisRunner:
    def __init__(
        self,
        store: AnalysisStore,
        agents: AgentsGateway,
        report: ReportGateway,
        callback: CallbackSender,
        settings: Settings,
        summarizer: Summarizer | None = None,
    ) -> None:
        self.store = store
        self.agents = agents
        self.report = report
        self.callback = callback
        self.settings = settings
        self.summarizer = summarizer  # None -> template summary
        self._tasks: set[asyncio.Task] = set()

    # ------------------------------------------------------------------ scheduling

    def schedule(self, analysis_id: str) -> asyncio.Task:
        task = asyncio.create_task(self.run_analysis(analysis_id), name=f"analysis-{analysis_id}")
        self._tasks.add(task)  # keep a reference until done
        task.add_done_callback(self._tasks.discard)
        return task

    async def shutdown(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    # ------------------------------------------------------------------ pipeline

    async def run_analysis(self, analysis_id: str) -> None:
        brief, project_id, callback_url = self.store.get_project(analysis_id)
        try:
            self.store.set_status(analysis_id, AnalysisStatus.RUNNING)
            results = await self.run_agents(analysis_id, brief, project_id)
            synthesis = await self.synthesize(brief, results)
            if synthesis is None:
                ok_count = sum(r.status is AgentStatus.OK for r in results.values())
                error = (
                    f"Analyse incomplète : seulement {ok_count} agents sur 4 ont répondu "
                    f"(minimum {self.settings.min_agents_ok})"
                )
                self.store.set_result(analysis_id, AnalysisStatus.FAILED, None, None, error)
            else:
                self.store.set_result(analysis_id, AnalysisStatus.RUNNING, synthesis, None, None)
                report_id, report_error = await self.generate_report(analysis_id, brief)
                self.store.set_result(analysis_id, AnalysisStatus.DONE, synthesis, report_id, report_error)
        except asyncio.CancelledError:
            # Service shutdown: record FAILED *and* tell the Projects Service, so the project does not stay ANALYZING.
            self.store.set_result(analysis_id, AnalysisStatus.FAILED, None, None, CANCELLED_ERROR)
            try:
                await asyncio.wait_for(self.notify(analysis_id, callback_url), SHUTDOWN_CALLBACK_TIMEOUT_S)
            except (TimeoutError, asyncio.CancelledError):
                logger.warning("shutdown callback for analysis %s not confirmed in time", analysis_id)
            raise
        except Exception as exc:  # noqa: BLE001 - any failure ends the analysis as FAILED
            logger.exception("analysis %s failed", analysis_id)
            self.store.set_result(analysis_id, AnalysisStatus.FAILED, None, None, f"Erreur inattendue : {exc}"[:MAX_ERROR_LEN])
        await self.notify(analysis_id, callback_url)

    async def run_agents(self, analysis_id: str, brief: ProjectBrief, project_id: str = "") -> dict[str, AgentResult]:
        """The four agents run concurrently; each run_agent persists its own result as soon as it arrives."""
        results = await asyncio.gather(
            *(self.run_agent(analysis_id, name, brief, project_id) for name in AGENT_NAMES)
        )
        return dict(zip(AGENT_NAMES, results))

    @property
    def safety_timeout_s(self) -> float:
        """Outer limit per agent. The gateway owns the real deadline (AGENT_TIMEOUT_S per attempt, 1 retry),
        so this only catches a gateway that hangs: 2 attempts + retry pause + margin."""
        return 2 * self.settings.agent_timeout_s + 5

    async def run_agent(self, analysis_id: str, name: str, brief: ProjectBrief, project_id: str = "") -> AgentResult:
        """One agent; its result is stored as soon as it arrives. Failures become a FAILED result."""
        started = time.perf_counter()
        try:
            result = await asyncio.wait_for(
                self.agents.analyze(name, analysis_id, brief, project_id), timeout=self.safety_timeout_s
            )
        except TimeoutError:
            result = AgentResult(agent=name, status=AgentStatus.FAILED, error=f"Délai dépassé ({self.safety_timeout_s:.0f} s)")
        except Exception as exc:  # noqa: BLE001
            logger.warning("agent %s failed for analysis %s: %s", name, analysis_id, exc)
            result = AgentResult(agent=name, status=AgentStatus.FAILED, error=str(exc)[:MAX_ERROR_LEN] or type(exc).__name__)
        if result.duration_ms is None:
            result = result.model_copy(update={"duration_ms": int((time.perf_counter() - started) * 1000)})
        self.store.update_agent(analysis_id, name, result)
        logger.info(
            "agent_result analysis_id=%s agent=%s status=%s duration_ms=%s%s",
            analysis_id, name, result.status.value, result.duration_ms,
            f" error={result.error!r}" if result.error else "",
        )
        return result

    async def synthesize(self, brief: ProjectBrief, results: dict[str, AgentResult]) -> Synthesis | None:
        """§6 synthesis; None when fewer than MIN_AGENTS_OK agents are OK."""
        return await build_synthesis(brief, results, self.summarizer, self.settings.min_agents_ok)

    async def generate_report(self, analysis_id: str, brief: ProjectBrief) -> tuple[str | None, str | None]:
        """(report_id, error). A report failure does not fail the analysis: DONE with report_id null,
        `error` = « Rapport non généré : <raison courte> », the agent results and synthesis stay visible."""
        try:
            return await self.report.generate(brief, self.store.get(analysis_id)), None
        except ReportGenerationError as exc:
            reason = str(exc)
        except Exception as exc:  # noqa: BLE001 - unexpected gateway error, same outcome
            logger.exception("report gateway crashed for analysis %s", analysis_id)
            reason = f"{type(exc).__name__}: {exc}"
        logger.warning("report not generated analysis_id=%s: %s", analysis_id, reason)
        return None, f"Rapport non généré : {reason}"[:MAX_ERROR_LEN]

    async def notify_recovered(self, analysis_ids: list[str]) -> None:
        """Send the FAILED callback for analyses interrupted by a crash (marked FAILED at startup)."""
        for analysis_id in analysis_ids:
            _, _, callback_url = self.store.get_project(analysis_id)
            await self.notify(analysis_id, callback_url)

    def schedule_recovered(self, analysis_ids: list[str]) -> None:
        if analysis_ids:
            task = asyncio.create_task(self.notify_recovered(analysis_ids), name="notify-recovered")
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def notify(self, analysis_id: str, callback_url: str) -> None:
        view = self.store.get(analysis_id)
        payload = AnalysisCallback(
            analysis_id=analysis_id,
            status=view.status.value,
            overall_score=view.synthesis.overall_score if view.synthesis else None,
            verdict=view.synthesis.verdict if view.synthesis else None,
            report_id=view.report_id,
            error=view.error,
        )
        try:
            await self.callback.send(callback_url, payload)
        except Exception:  # noqa: BLE001 - a callback failure never fails the analysis
            logger.exception("callback failed for analysis %s", analysis_id)
