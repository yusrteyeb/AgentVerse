"""Send a sample brief to a running agent and print the response.

Usage (from agents/):  .\\.venv\\Scripts\\python scripts\\call_agent.py <port> [host]
Example:               .\\.venv\\Scripts\\python scripts\\call_agent.py 50051
"""

from __future__ import annotations

import asyncio
import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import grpc  # noqa: E402
from google.protobuf.json_format import MessageToDict  # noqa: E402

from agentverse_agents.proto import agents_pb2 as pb  # noqa: E402
from agentverse_agents.proto import agents_pb2_grpc as pb_grpc  # noqa: E402

SAMPLE = pb.ProjectBrief(
    project_id=str(uuid.uuid4()),
    title="Plateforme de livraison agricole",
    description=(
        "Une application mobile qui relie les petits agriculteurs aux restaurants du Grand Tunis, "
        "avec commande en ligne, paiement mobile et livraison le jour même."
    ),
    sector="Agritech",
    target_market="Restaurants et hôtels du Grand Tunis",
    budget=50000,
    currency="TND",
    horizon_months=12,
    assumptions="50 restaurants clients la première année ; commission de 8 % par commande.",
)


async def main(port: int, host: str) -> int:
    async with grpc.aio.insecure_channel(f"{host}:{port}") as channel:
        stub = pb_grpc.AgentServiceStub(channel)
        try:
            health = await stub.Health(pb.HealthRequest(), timeout=5)
            print(f"Health: agent={health.agent} status={health.status}")
            response = await stub.Analyze(
                pb.AnalyzeRequest(analysis_id=str(uuid.uuid4()), project=SAMPLE, language="fr"), timeout=120
            )
        except grpc.aio.AioRpcError as exc:
            print(f"gRPC error: {exc.code().name}: {exc.details()}", file=sys.stderr)
            return 1
    data = MessageToDict(response, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(asyncio.run(main(int(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "localhost")))
