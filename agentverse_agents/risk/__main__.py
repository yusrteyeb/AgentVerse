"""python -m agentverse_agents.risk  (GRPC_PORT defaults to 50054)"""

from ..common.server import run
from .agent import RiskAgent

if __name__ == "__main__":
    run(RiskAgent, default_port=50054)
