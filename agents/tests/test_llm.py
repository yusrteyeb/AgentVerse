"""AnthropicLLMClient through the real SDK with a fake HTTP transport (no network)."""

import json
import logging

import anthropic
import httpx2
import pytest

from agentverse_agents.common.llm import FALLBACK_BETA, AnthropicLLMClient, LLMError, get_llm_client
from agentverse_agents.common.models import AgentOutput
from agentverse_agents.common.settings import Settings

SECRET = "sk-ant-test-secret-123"

VALID = {
    "score": 105,
    "summary": "Projet prometteur.",
    "findings": [{"title": "Concurrence", "detail": "Forte", "severity": "MEDIUM"}],
    "recommendations": ["Tester le marché"],
    "metrics": [{"name": "tam", "value": 1000000, "unit": "TND"}],
    "confidence": 0.8,
}


def message(content, stop_reason="end_turn") -> dict:
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": "claude-sonnet-5-5",
        "content": content,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 100, "output_tokens": 50},
    }


def text(payload) -> list[dict]:
    return [{"type": "text", "text": payload if isinstance(payload, str) else json.dumps(payload)}]


class FakeAPI:
    """Serves the queued responses in order and records the requests."""

    def __init__(self, *responses: httpx2.Response) -> None:
        self.responses = list(responses)
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        return self.responses.pop(0)

    def body(self, i: int = 0) -> dict:
        return json.loads(self.requests[i].content)


def make_client(api: FakeAPI, **settings) -> AnthropicLLMClient:
    cfg = Settings(_env_file=None, llm_provider="anthropic", anthropic_api_key=SECRET, **settings)
    sdk = anthropic.AsyncAnthropic(
        api_key=SECRET, max_retries=0, http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(api))
    )
    return AnthropicLLMClient(cfg, client=sdk)


async def test_structured_output_request_and_parse():
    api = FakeAPI(httpx2.Response(200, json=message(text(VALID))))
    out = await make_client(api).complete_json("system fr", "user fr", AgentOutput)

    assert isinstance(out, AgentOutput)
    assert out.score == 100  # clamped by the model validator
    assert out.findings[0].title == "Concurrence"

    body = api.body()
    assert body["model"] == "claude-sonnet-5-5"
    assert body["max_tokens"] == 2000
    assert body["system"] == "system fr"
    assert body["messages"] == [{"role": "user", "content": "user fr"}]
    assert body["output_config"]["effort"] == "low"
    fmt = body["output_config"]["format"]
    assert fmt["type"] == "json_schema"
    assert set(fmt["schema"]["required"]) >= {"score", "summary", "confidence"}
    assert body["fallbacks"] == "default"
    assert FALLBACK_BETA in api.requests[0].headers["anthropic-beta"]
    assert "thinking" not in body and "temperature" not in body


async def test_fallbacks_can_be_disabled():
    api = FakeAPI(httpx2.Response(200, json=message(text(VALID))))
    await make_client(api, llm_fallbacks=False).complete_json("s", "u", AgentOutput)
    assert "fallbacks" not in api.body()
    assert FALLBACK_BETA not in api.requests[0].headers.get("anthropic-beta", "")


async def test_invalid_output_is_retried_once():
    api = FakeAPI(
        httpx2.Response(200, json=message(text('{"score": 50, "summary": "tronqué'))),
        httpx2.Response(200, json=message(text(VALID))),
    )
    out = await make_client(api).complete_json("s", "u", AgentOutput)
    assert out.summary == "Projet prometteur."
    assert len(api.requests) == 2


async def test_invalid_output_twice_raises():
    bad = httpx2.Response(200, json=message(text({"score": "beaucoup"})))
    api = FakeAPI(bad, httpx2.Response(200, json=message(text({"oops": True}))))
    with pytest.raises(LLMError, match="unusable after 2 attempts"):
        await make_client(api).complete_json("s", "u", AgentOutput)
    assert len(api.requests) == 2


async def test_truncated_output_is_retried():
    api = FakeAPI(
        httpx2.Response(200, json=message([], stop_reason="max_tokens")),
        httpx2.Response(200, json=message(text(VALID))),
    )
    assert (await make_client(api).complete_json("s", "u", AgentOutput)).score == 100


async def test_refusal_raises():
    api = FakeAPI(httpx2.Response(200, json=message([], stop_reason="refusal")))
    with pytest.raises(LLMError, match="declined"):
        await make_client(api).complete_json("s", "u", AgentOutput)


@pytest.mark.parametrize(
    ("status", "expected"),
    [(500, "LLM API error 500"), (429, "LLM rate limited"), (401, "LLM authentication failed")],
)
async def test_api_errors_become_llm_errors(status, expected):
    error = {"type": "error", "error": {"type": "api_error", "message": "nope"}}
    api = FakeAPI(httpx2.Response(status, json=error))
    with pytest.raises(LLMError) as err:
        await make_client(api).complete_json("s", "u", AgentOutput)
    assert str(err.value) == expected


def test_get_llm_client_modes(caplog):
    with caplog.at_level(logging.INFO):
        assert get_llm_client(Settings(_env_file=None)) is None
        assert get_llm_client(Settings(_env_file=None, llm_provider="anthropic")) is None
        client = get_llm_client(Settings(_env_file=None, llm_provider="anthropic", anthropic_api_key=SECRET))
    assert isinstance(client, AnthropicLLMClient)
    assert "LLM mode: mock" in caplog.text and "LLM mode: anthropic" in caplog.text
    assert SECRET not in caplog.text
    assert SECRET not in repr(client)
    assert SECRET not in repr(Settings(_env_file=None, anthropic_api_key=SECRET))
