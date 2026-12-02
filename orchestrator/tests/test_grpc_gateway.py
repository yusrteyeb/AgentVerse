"""GrpcAgentsGateway against fake agents served with grpc.aio (no dependency on the agents/ package)."""

import asyncio
import json
import socket
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

import grpc
import httpx
import pytest
from jsonschema import Draft202012Validator

from app.config import AGENT_NAMES, Settings
from app.gateways import LoggingCallbackSender
from app.gateways.agents import GrpcAgentsGateway, build_request
from app.grpc_gen import agents_pb2 as pb
from app.grpc_gen import agents_pb2_grpc as pb_grpc
from app.main import create_app
from app.schemas import AgentStatus, ProjectBrief, Severity

from .conftest import CONTRACTS, SAMPLE_BODY

BRIEF = ProjectBrief.model_validate(SAMPLE_BODY["project"])


@dataclass
class Behaviour:
    delay_s: float = 0.0
    abort: grpc.StatusCode | None = None
    abort_message: str = "boom"
    fail_first_only: bool = False  # abort on the first call, succeed on the retry
    calls: int = 0
    requests: list = field(default_factory=list)


class FakeAgent(pb_grpc.AgentServiceServicer):
    def __init__(self, name: str, behaviour: Behaviour) -> None:
        self.name = name
        self.b = behaviour

    async def Analyze(self, request, context):
        self.b.calls += 1
        self.b.requests.append(request)
        await asyncio.sleep(self.b.delay_s)
        if self.b.abort is not None and not (self.b.fail_first_only and self.b.calls > 1):
            await context.abort(self.b.abort, self.b.abort_message)
        return pb.AnalyzeResponse(
            agent=self.name,
            score=60 + len(self.name),
            summary=f"Analyse {self.name}",
            findings=[
                pb.Finding(title="Risque A", detail="Détail", severity=pb.HIGH),
                pb.Finding(title="Risque B", detail="Détail", severity=pb.SEVERITY_UNSPECIFIED),
            ],
            recommendations=["Agir"],
            metrics=[pb.Metric(name="m", value=1.5, unit="u")],
            confidence=0.7,
            model="fake",
        )

    async def Health(self, request, context):
        return pb.HealthResponse(agent=self.name, status="SERVING")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@asynccontextmanager
async def fake_agents(behaviours: dict[str, Behaviour], down: set[str] = frozenset(), timeout_s: float = 5.0):
    """Serve one fake per agent (except `down` ones: their address has nothing listening)."""
    servers, addrs = [], {}
    for name in AGENT_NAMES:
        if name in down:
            addrs[name] = f"127.0.0.1:{free_port()}"
            continue
        server = grpc.aio.server()
        pb_grpc.add_AgentServiceServicer_to_server(FakeAgent(name, behaviours.setdefault(name, Behaviour())), server)
        port = server.add_insecure_port("127.0.0.1:0")
        await server.start()
        servers.append(server)
        addrs[name] = f"127.0.0.1:{port}"
    settings = Settings(
        _env_file=None, agents_mode="grpc", agent_timeout_s=timeout_s,
        **{f"agent_{n}_addr": a for n, a in addrs.items()},
    )
    try:
        yield settings
    finally:
        await asyncio.gather(*(s.stop(None) for s in servers))


async def analyze_all(gateway: GrpcAgentsGateway) -> dict:
    results = await asyncio.gather(*(gateway.analyze(n, "a-1", BRIEF, "p-1") for n in AGENT_NAMES))
    return dict(zip(AGENT_NAMES, results))


def test_build_request():
    req = build_request("a-1", "p-1", BRIEF)
    assert req.language == "fr" and req.analysis_id == "a-1" and req.project.project_id == "p-1"
    assert req.project.assumptions == "" and req.project.budget == 50000 and req.project.horizon_months == 12


async def test_all_ok_in_parallel():
    behaviours = {n: Behaviour(delay_s=0.4) for n in AGENT_NAMES}
    async with fake_agents(behaviours) as settings:
        gateway = GrpcAgentsGateway(settings, retry_delay_s=0.05)
        try:
            started = time.perf_counter()
            results = await analyze_all(gateway)
            elapsed = time.perf_counter() - started
        finally:
            await gateway.close()

    assert elapsed < 1.0, f"took {elapsed:.2f}s: calls were not parallel (sum would be 1.6s)"
    for name, r in results.items():
        assert r.status is AgentStatus.OK and r.agent == name and r.score == 60 + len(name)
        assert [f.severity for f in r.findings] == [Severity.HIGH, Severity.LOW]  # UNSPECIFIED -> LOW
        assert r.duration_ms >= 400 and r.error is None
    assert all(b.calls == 1 for b in behaviours.values())


async def test_internal_error_fails_one_agent():
    behaviours = {"market": Behaviour(abort=grpc.StatusCode.INTERNAL, abort_message="LLM timeout")}
    async with fake_agents(behaviours) as settings:
        gateway = GrpcAgentsGateway(settings, retry_delay_s=0.05)
        try:
            results = await analyze_all(gateway)
        finally:
            await gateway.close()
    assert results["market"].status is AgentStatus.FAILED
    assert results["market"].error == "INTERNAL: LLM timeout"
    assert behaviours["market"].calls == 1  # INTERNAL is not retried
    assert all(results[n].status is AgentStatus.OK for n in ("financial", "technical", "risk"))


async def test_deadline_exceeded_is_retried_once():
    behaviours = {"technical": Behaviour(delay_s=1.0)}
    async with fake_agents(behaviours, timeout_s=0.3) as settings:
        gateway = GrpcAgentsGateway(settings, retry_delay_s=0.05)
        try:
            result = await gateway.analyze("technical", "a-1", BRIEF)
        finally:
            await gateway.close()
    assert result.status is AgentStatus.FAILED
    assert result.error.startswith("DEADLINE_EXCEEDED")
    assert behaviours["technical"].calls == 2


async def test_unavailable_retry_can_succeed():
    behaviours = {"risk": Behaviour(abort=grpc.StatusCode.UNAVAILABLE, fail_first_only=True)}
    async with fake_agents(behaviours) as settings:
        gateway = GrpcAgentsGateway(settings, retry_delay_s=0.05)
        try:
            result = await gateway.analyze("risk", "a-1", BRIEF)
        finally:
            await gateway.close()
    assert result.status is AgentStatus.OK and behaviours["risk"].calls == 2


async def test_nothing_listening_is_unavailable():
    async with fake_agents({}, down={"financial"}) as settings:
        gateway = GrpcAgentsGateway(settings, retry_delay_s=0.05)
        try:
            results = await analyze_all(gateway)
            health = await gateway.health()
        finally:
            await gateway.close()
    assert results["financial"].status is AgentStatus.FAILED
    assert results["financial"].error.startswith("UNAVAILABLE")
    assert health == {"financial": "down", "technical": "up", "market": "up", "risk": "up"}


@pytest.fixture
def schema_validator() -> Draft202012Validator:
    return Draft202012Validator(json.loads((CONTRACTS / "synthesis.schema.json").read_text(encoding="utf-8")))


async def test_full_analysis_in_grpc_mode(tmp_path, schema_validator):
    """create_app in grpc mode, driven in this event loop (ASGI transport + lifespan)."""
    behaviours = {n: Behaviour(delay_s=0.1) for n in AGENT_NAMES}
    async with fake_agents(behaviours, down={"risk"}) as settings:
        settings = settings.model_copy(update={"orch_db": str(tmp_path / "orch.db")})
        callback = LoggingCallbackSender()
        app = create_app(settings, callback=callback)
        async with app.router.lifespan_context(app):
            app.state.runner.agents.retry_delay_s = 0.05
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                health = (await client.get("/health")).json()
                analysis_id = (await client.post("/analyses", json=SAMPLE_BODY)).json()["analysis_id"]
                for _ in range(200):
                    view = (await client.get(f"/analyses/{analysis_id}")).json()
                    if view["status"] in ("DONE", "FAILED"):
                        break
                    await asyncio.sleep(0.05)

    assert health["agents"] == {"financial": "up", "technical": "up", "market": "up", "risk": "down"}
    assert view["status"] == "DONE", view
    assert {n: a["status"] for n, a in view["agents"].items()} == {
        "financial": "OK", "technical": "OK", "market": "OK", "risk": "FAILED",
    }
    assert view["agents"]["risk"]["error"].startswith("UNAVAILABLE")
    assert view["synthesis"]["missing_agents"] == ["risk"]
    assert not [e.message for e in schema_validator.iter_errors(view)]
    sent = behaviours["financial"].requests[0]
    assert sent.analysis_id == analysis_id and sent.project.project_id == SAMPLE_BODY["project_id"]
    assert callback.sent[-1][1].status == "DONE"
