import grpc
import pytest

from agentverse_agents.common.base import BaseAgent
from agentverse_agents.common.convert import brief_to_proto
from agentverse_agents.common.llm import LLMError
from agentverse_agents.common.models import AgentOutput, Finding, Metric, ProjectBrief, Severity
from agentverse_agents.common.server import start_server
from agentverse_agents.proto import agents_pb2 as pb
from agentverse_agents.proto import agents_pb2_grpc as pb_grpc


class EchoAgent(BaseAgent):
    """Echoes the brief back so the test can check the full request/response path."""

    name = "technical"
    system_prompt = "Echo."
    required_metrics = {"complexity": "1-5"}

    def mock_analyze(self, brief: ProjectBrief) -> AgentOutput:
        return AgentOutput(
            score=int(brief.budget) % 101,
            summary=f"{brief.title} | {brief.currency} | {brief.horizon_months}",
            findings=[Finding(title=brief.sector, detail=brief.description, severity=Severity.HIGH)],
            recommendations=[brief.target_market],
            metrics=[Metric(name="complexity", value=3, unit="1-5")],
            confidence=0.9,
        )


class BrokenAgent(EchoAgent):
    def __init__(self, exc: Exception) -> None:
        super().__init__()
        self.exc = exc

    async def analyze(self, brief):
        raise self.exc


@pytest.fixture
async def make_stub():
    servers, channels = [], []

    async def _make(agent: BaseAgent) -> pb_grpc.AgentServiceStub:
        server, port = await start_server(agent, 0, host="127.0.0.1")
        channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
        servers.append(server)
        channels.append(channel)
        return pb_grpc.AgentServiceStub(channel)

    yield _make
    for channel in channels:
        await channel.close()
    for server in servers:
        await server.stop(None)


async def test_analyze_over_grpc(make_stub, brief):
    stub = await make_stub(EchoAgent())
    resp = await stub.Analyze(pb.AnalyzeRequest(analysis_id="a-1", project=brief_to_proto(brief), language="fr"))
    assert resp.agent == "technical"
    assert resp.model == "mock"
    assert resp.score == 50000 % 101
    assert resp.summary == f"{brief.title} | TND | 12"
    assert resp.findings[0].severity == pb.HIGH and resp.findings[0].detail == brief.description
    assert list(resp.recommendations) == [brief.target_market]
    assert [(m.name, m.value, m.unit) for m in resp.metrics] == [("complexity", 3.0, "1-5")]
    assert resp.confidence == pytest.approx(0.9)


async def test_health_over_grpc(make_stub):
    stub = await make_stub(EchoAgent())
    resp = await stub.Health(pb.HealthRequest())
    assert (resp.agent, resp.status) == ("technical", "SERVING")


@pytest.mark.parametrize("field", ["title", "description"])
async def test_empty_title_or_description_is_invalid_argument(make_stub, brief, field):
    stub = await make_stub(EchoAgent())
    project = brief_to_proto(brief)
    setattr(project, field, "   ")
    with pytest.raises(grpc.aio.AioRpcError) as err:
        await stub.Analyze(pb.AnalyzeRequest(analysis_id="a-2", project=project))
    assert err.value.code() == grpc.StatusCode.INVALID_ARGUMENT


@pytest.mark.parametrize(
    ("exc", "message"),
    [(LLMError("LLM timeout"), "LLM timeout"), (ValueError("boom"), "ValueError: boom")],
)
async def test_agent_errors_are_internal(make_stub, brief, exc, message):
    stub = await make_stub(BrokenAgent(exc))
    with pytest.raises(grpc.aio.AioRpcError) as err:
        await stub.Analyze(pb.AnalyzeRequest(analysis_id="a-3", project=brief_to_proto(brief)))
    assert err.value.code() == grpc.StatusCode.INTERNAL
    assert err.value.details() == message
