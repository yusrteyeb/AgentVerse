"""python -m agentverse_agents.technical  (GRPC_PORT defaults to 50052)"""

from ..common.server import run
from .agent import TechnicalAgent

if __name__ == "__main__":
    run(TechnicalAgent, default_port=50052)
