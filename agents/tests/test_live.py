"""Real Anthropic API call. Runs only with ANTHROPIC_API_KEY set: pytest -m live"""

import os

import pytest

from agentverse_agents.common.llm import AnthropicLLMClient
from agentverse_agents.common.models import AgentOutput
from agentverse_agents.common.prompting import build_system_prompt
from agentverse_agents.common.settings import Settings

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not os.environ.get("ANTHROPIC_API_KEY"), reason="ANTHROPIC_API_KEY not set"),
]


async def test_live_structured_output(brief):
    settings = Settings(llm_provider="anthropic", anthropic_api_key=os.environ["ANTHROPIC_API_KEY"])
    client = AnthropicLLMClient(settings)
    out = await client.complete_json(
        build_system_prompt("Tu es un analyste de marché."),
        f"Analyse brièvement ce projet : {brief.title}. {brief.description}",
        AgentOutput,
    )
    assert isinstance(out, AgentOutput)
    assert 0 <= out.score <= 100 and out.summary
