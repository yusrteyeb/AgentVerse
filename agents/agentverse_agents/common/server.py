"""Reusable async gRPC server exposing a BaseAgent as AgentService (contracts/agents.proto)."""

from __future__ import annotations

import asyncio
import logging
import signal
import time
from collections.abc import Callable

import grpc

from ..proto import agents_pb2 as pb
from ..proto import agents_pb2_grpc as pb_grpc
from .base import BaseAgent
from .convert import brief_from_proto, output_to_response
from .llm import LLMClient, LLMError, get_llm_client
from .settings import get_settings

logger = logging.getLogger(__name__)

SHUTDOWN_GRACE_S = 5.0
MAX_ERROR_LEN = 200


class AgentServicer(pb_grpc.AgentServiceServicer):
    def __init__(self, agent: BaseAgent) -> None:
        self.agent = agent

    async def Analyze(self, request: pb.AnalyzeRequest, context: grpc.aio.ServicerContext) -> pb.AnalyzeResponse:
        project = request.project
        if not project.title.strip() or not project.description.strip():
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "project title and description are required")

        started = time.perf_counter()
        try:
            output, model = await self.agent.analyze(brief_from_proto(project))
        except LLMError as exc:
            logger.error("[%s] analysis_id=%s LLM failure: %s", self.agent.name, request.analysis_id, exc)
            await context.abort(grpc.StatusCode.INTERNAL, str(exc)[:MAX_ERROR_LEN])
        except Exception as exc:
            logger.exception("[%s] analysis_id=%s unexpected error", self.agent.name, request.analysis_id)
            await context.abort(grpc.StatusCode.INTERNAL, f"{type(exc).__name__}: {exc}"[:MAX_ERROR_LEN])

        duration_ms = int((time.perf_counter() - started) * 1000)
        logger.info(
            "[%s] analysis_id=%s project_id=%s score=%d model=%s duration_ms=%d",
            self.agent.name, request.analysis_id, project.project_id, output.score, model, duration_ms,
        )
        return output_to_response(output, self.agent.name, model)

    async def Health(self, request: pb.HealthRequest, context: grpc.aio.ServicerContext) -> pb.HealthResponse:
        return pb.HealthResponse(agent=self.agent.name, status="SERVING")


async def start_server(agent: BaseAgent, port: int, host: str = "[::]") -> tuple[grpc.aio.Server, int]:
    """Create and start the server; returns (server, bound port). Port 0 picks a free port."""
    server = grpc.aio.server()
    pb_grpc.add_AgentServiceServicer_to_server(AgentServicer(agent), server)
    bound = server.add_insecure_port(f"{host}:{port}")
    if bound == 0:
        raise RuntimeError(f"could not bind gRPC port {port}")
    await server.start()
    return server, bound


async def serve(agent: BaseAgent, port: int) -> None:
    """Serve until Ctrl+C / SIGTERM, then shut down gracefully."""
    server, bound = await start_server(agent, port)
    logger.info("[%s] gRPC AgentService listening on port %d (model=%s)", agent.name, bound, agent.model_name)

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError, ValueError):
            pass  # Windows: Ctrl+C cancels the task via asyncio.run instead
    try:
        await stop.wait()
    finally:
        logger.info("[%s] shutting down (grace %.0fs)", agent.name, SHUTDOWN_GRACE_S)
        await server.stop(SHUTDOWN_GRACE_S)


def run(agent_factory: Callable[[LLMClient | None], BaseAgent], default_port: int) -> None:
    """Entry point used by each agent's __main__.py: settings -> LLM client -> agent -> serve."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = get_settings()
    agent = agent_factory(get_llm_client(settings))
    port = settings.grpc_port or default_port
    try:
        asyncio.run(serve(agent, port))
    except KeyboardInterrupt:
        pass
    logger.info("[%s] stopped", agent.name)
