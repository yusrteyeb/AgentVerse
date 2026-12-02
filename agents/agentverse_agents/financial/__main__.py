"""python -m agentverse_agents.financial  (GRPC_PORT defaults to 50051)"""

from ..common.server import run
from .agent import FinancialAgent

if __name__ == "__main__":
    run(FinancialAgent, default_port=50051)
