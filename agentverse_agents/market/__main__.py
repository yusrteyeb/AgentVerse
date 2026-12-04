"""python -m agentverse_agents.market  (GRPC_PORT defaults to 50053)"""

from ..common.server import run
from .agent import MarketAgent

if __name__ == "__main__":
    run(MarketAgent, default_port=50053)
