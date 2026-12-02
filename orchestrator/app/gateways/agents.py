"""Agents gateway: AgentsGateway.analyze(agent_name, analysis_id, brief) -> AgentResult.

`MockAgentsGateway` fakes the four agents (random delay, deterministic plausible results with the
mandatory metrics of ARCHITECTURE §5.3). `GrpcAgentsGateway` calls the real agents
(contracts/agents.proto) with one long-lived channel per agent, a deadline per call and one retry.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import random
import time
from typing import Protocol

import grpc
from pydantic import ValidationError

from ..config import AGENT_NAMES, Settings
from ..grpc_gen import agents_pb2 as pb
from ..grpc_gen import agents_pb2_grpc as pb_grpc
from ..schemas import AgentResult, AgentStatus, Finding, Metric, ProjectBrief, Severity

logger = logging.getLogger(__name__)


class AgentsGateway(Protocol):
    async def analyze(
        self, agent_name: str, analysis_id: str, brief: ProjectBrief, project_id: str = ""
    ) -> AgentResult:
        """Return the agent's result (OK or FAILED). May raise; the runner then records it as FAILED."""
        ...

    async def health(self) -> dict[str, str]:
        """{"financial": "up" | "down", ...}"""
        ...

    async def close(self) -> None:
        """Release connections (called on app shutdown)."""
        ...


def _rng(brief: ProjectBrief, agent_name: str) -> random.Random:
    key = f"{agent_name}|{brief.title}|{brief.description}|{brief.budget:.2f}".encode()
    return random.Random(int.from_bytes(hashlib.sha256(key).digest()[:8], "big"))


def _mock_metrics(agent_name: str, brief: ProjectBrief, rng: random.Random, findings: list[Finding]) -> list[Metric]:
    cur = brief.currency
    budget = brief.budget or 30_000.0
    if agent_name == "financial":
        investment = round(budget * rng.uniform(0.7, 1.3), -2)
        monthly = round(investment * rng.uniform(0.04, 0.09), -2)
        return [
            Metric(name="initial_investment", value=investment, unit=cur),
            Metric(name="monthly_operating_cost", value=monthly, unit=cur),
            Metric(name="revenue_year1", value=round(monthly * 12 * rng.uniform(0.6, 1.4), -2), unit=cur),
            Metric(name="break_even_months", value=float(rng.randint(6, 48)), unit="months"),
            Metric(name="roi_3y", value=round(rng.uniform(-20, 110), 1), unit="%"),
        ]
    if agent_name == "technical":
        complexity = rng.randint(1, 5)
        return [
            Metric(name="complexity", value=float(complexity), unit="1-5"),
            Metric(name="team_size", value=float(min(12, 2 + complexity + rng.randint(0, 2))), unit="people"),
            Metric(name="mvp_duration", value=float(min(18, 1 + 2 * complexity + rng.randint(0, 2))), unit="months"),
            Metric(name="tech_readiness", value=float(rng.randint(50, 95)), unit="%"),
        ]
    if agent_name == "market":
        tam = round(rng.uniform(50e6, 500e6), -6)
        sam = round(tam * rng.uniform(0.05, 0.4), -5)
        return [
            Metric(name="tam", value=tam, unit=cur),
            Metric(name="sam", value=sam, unit=cur),
            Metric(name="som", value=round(sam * rng.uniform(0.005, 0.05), -3), unit=cur),
            Metric(name="competitors_count", value=float(rng.randint(2, 25)), unit="count"),
            Metric(name="demand_level", value=float(rng.randint(2, 5)), unit="1-5"),
        ]
    counts = {sev: float(sum(f.severity is sev for f in findings)) for sev in Severity}
    return [
        Metric(name="high_risks", value=counts[Severity.HIGH], unit="count"),
        Metric(name="medium_risks", value=counts[Severity.MEDIUM], unit="count"),
        Metric(name="low_risks", value=counts[Severity.LOW], unit="count"),
        Metric(name="residual_risk", value=float(rng.randint(2, 4)), unit="1-5"),
    ]


# (complement after a feminine noun: "analyse …", first finding, first recommendation)
_LABELS = {
    "financial": ("financière", "Rentabilité à confirmer", "Établir un plan de trésorerie sur 12 mois."),
    "technical": ("technique", "Complexité de l'intégration", "Limiter le MVP aux parcours essentiels."),
    "market": ("de marché", "Concurrence à surveiller", "Valider la demande par un pilote client."),
    "risk": ("des risques", "Dépendance aux fondateurs", "Documenter les processus clés."),
}


def mock_result(agent_name: str, brief: ProjectBrief) -> AgentResult:
    """Deterministic plausible result for one agent (independent from the agents package)."""
    rng = _rng(brief, agent_name)
    label, finding_title, recommendation = _LABELS[agent_name]
    severities = [rng.choice([Severity.LOW, Severity.MEDIUM, Severity.MEDIUM, Severity.HIGH]) for _ in range(3)]
    findings = [
        Finding(title=finding_title, detail=f"Constat simulé de l'analyse {label} pour « {brief.title} ».", severity=severities[0]),
        Finding(title=f"Hypothèse {label} à valider", detail="Estimation heuristique (mode simulé).", severity=severities[1]),
        Finding(title=f"Point de vigilance de l'analyse {label}", detail=f"Secteur {brief.sector}.", severity=severities[2]),
    ]
    return AgentResult(
        agent=agent_name,
        status=AgentStatus.OK,
        score=rng.randint(45, 88),
        summary=f"Analyse {label} simulée de « {brief.title} » ({brief.sector}).",
        confidence=round(rng.uniform(0.4, 0.6), 2),
        findings=findings,
        recommendations=[recommendation, f"Approfondir l'analyse {label} avec des données réelles."],
        metrics=_mock_metrics(agent_name, brief, rng, findings),
    )


class MockAgentsGateway:
    def __init__(self, delay_range: tuple[float, float] = (0.5, 2.5), delays: dict[str, float] | None = None) -> None:
        self.delay_range = delay_range
        self.delays = delays or {}  # fixed per-agent delays (tests)

    async def analyze(
        self, agent_name: str, analysis_id: str, brief: ProjectBrief, project_id: str = ""
    ) -> AgentResult:
        started = time.perf_counter()
        delay = self.delays.get(agent_name, random.uniform(*self.delay_range))
        await asyncio.sleep(delay)
        result = mock_result(agent_name, brief)
        return result.model_copy(update={"duration_ms": int((time.perf_counter() - started) * 1000)})

    async def health(self) -> dict[str, str]:
        return {name: "up" for name in _LABELS}

    async def close(self) -> None:
        return None


# --------------------------------------------------------------------------- gRPC

RETRYABLE = frozenset({grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED})
HEALTH_TIMEOUT_S = 2.0
MAX_ERROR_LEN = 200


def build_request(analysis_id: str, project_id: str, brief: ProjectBrief) -> pb.AnalyzeRequest:
    return pb.AnalyzeRequest(
        analysis_id=analysis_id,
        language="fr",
        project=pb.ProjectBrief(
            project_id=project_id,
            title=brief.title,
            description=brief.description,
            sector=brief.sector,
            target_market=brief.target_market,
            budget=brief.budget,
            currency=brief.currency,
            horizon_months=brief.horizon_months,
            assumptions=brief.assumptions or "",
        ),
    )


def _severity(value: int) -> Severity:
    name = pb.Severity.Name(value) if value in pb.Severity.values() else "SEVERITY_UNSPECIFIED"
    return Severity(name) if name in Severity.__members__ else Severity.LOW


def response_to_result(agent_name: str, resp: pb.AnalyzeResponse, duration_ms: int) -> AgentResult:
    return AgentResult(
        agent=agent_name,
        status=AgentStatus.OK,
        score=resp.score,
        summary=resp.summary,
        confidence=resp.confidence,
        findings=[Finding(title=f.title, detail=f.detail, severity=_severity(f.severity)) for f in resp.findings],
        recommendations=list(resp.recommendations),
        metrics=[Metric(name=m.name, value=m.value, unit=m.unit) for m in resp.metrics],
        duration_ms=duration_ms,
    )


def _failed(agent_name: str, error: str, duration_ms: int) -> AgentResult:
    return AgentResult(agent=agent_name, status=AgentStatus.FAILED, error=error[:MAX_ERROR_LEN], duration_ms=duration_ms)


class GrpcAgentsGateway:
    """Real agents over gRPC. `analyze` never raises: failures come back as FAILED results."""

    def __init__(self, settings: Settings, retry_delay_s: float = 1.0) -> None:
        self.addresses = {name: settings.agent_addr(name) for name in AGENT_NAMES}
        self.timeout_s = settings.agent_timeout_s
        self.retry_delay_s = retry_delay_s
        self._channels: dict[str, grpc.aio.Channel] = {}

    def _stub(self, agent_name: str) -> pb_grpc.AgentServiceStub:
        channel = self._channels.get(agent_name)
        if channel is None:  # created lazily, inside the running event loop
            channel = grpc.aio.insecure_channel(self.addresses[agent_name])
            self._channels[agent_name] = channel
        return pb_grpc.AgentServiceStub(channel)

    async def close(self) -> None:
        channels, self._channels = list(self._channels.values()), {}
        await asyncio.gather(*(c.close() for c in channels), return_exceptions=True)

    async def analyze(
        self, agent_name: str, analysis_id: str, brief: ProjectBrief, project_id: str = ""
    ) -> AgentResult:
        request = build_request(analysis_id, project_id, brief)
        started = time.perf_counter()

        def elapsed() -> int:
            return int((time.perf_counter() - started) * 1000)

        for attempt in (1, 2):
            try:
                resp = await self._stub(agent_name).Analyze(request, timeout=self.timeout_s)
            except grpc.aio.AioRpcError as exc:
                code = exc.code()
                # gRPC transport details can be long ("failed to connect...; last error: ..."): keep the first clause.
                details = (exc.details() or "").split(";")[0].strip()
                if attempt == 1 and code in RETRYABLE:
                    logger.warning(
                        "agent_retry analysis_id=%s agent=%s code=%s retry_in_s=%.1f",
                        analysis_id, agent_name, code.name, self.retry_delay_s,
                    )
                    await asyncio.sleep(self.retry_delay_s)
                    continue
                return _failed(agent_name, f"{code.name}: {details or 'no details'}", elapsed())
            except Exception as exc:  # noqa: BLE001 - never raise
                return _failed(agent_name, f"{type(exc).__name__}: {exc}", elapsed())
            try:
                return response_to_result(agent_name, resp, elapsed())
            except ValidationError as exc:
                return _failed(agent_name, f"INVALID_RESPONSE: {exc.error_count()} invalid field(s)", elapsed())
        raise AssertionError("unreachable")

    async def _health_one(self, agent_name: str) -> str:
        try:
            resp = await self._stub(agent_name).Health(pb.HealthRequest(), timeout=HEALTH_TIMEOUT_S)
        except Exception:  # noqa: BLE001
            return "down"
        return "up" if resp.status == "SERVING" else "down"

    async def health(self) -> dict[str, str]:
        statuses = await asyncio.gather(*(self._health_one(name) for name in AGENT_NAMES))
        return dict(zip(AGENT_NAMES, statuses))


def get_agents_gateway(settings: Settings) -> AgentsGateway:
    if settings.agents_mode == "grpc":
        return GrpcAgentsGateway(settings)
    return MockAgentsGateway((settings.mock_agent_delay_min_s, settings.mock_agent_delay_max_s))
