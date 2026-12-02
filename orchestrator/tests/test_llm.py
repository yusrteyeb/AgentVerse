"""AnthropicSummarizer through the real SDK with a fake HTTP transport (no network)."""

import json
import logging

import anthropic
import httpx2

from app.config import Settings
from app.llm import FALLBACK_BETA, AnthropicSummarizer, TemplateSummarizer, get_summarizer
from app.schemas import Verdict
from app.synthesis import template_summary

from .test_synthesis import BRIEF, MIXED

SECRET = "sk-ant-test-secret-456"


def message(text: str | None, stop_reason: str = "end_turn") -> dict:
    content = [{"type": "text", "text": text}] if text is not None else []
    return {
        "id": "msg_test", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5",
        "content": content, "stop_reason": stop_reason, "stop_sequence": None,
        "usage": {"input_tokens": 200, "output_tokens": 80},
    }


class FakeAPI:
    def __init__(self, response: httpx2.Response) -> None:
        self.response = response
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        return self.response


def summarizer(api: FakeAPI, **settings) -> AnthropicSummarizer:
    cfg = Settings(_env_file=None, llm_provider="anthropic", anthropic_api_key=SECRET, **settings)
    sdk = anthropic.AsyncAnthropic(
        api_key=SECRET, max_retries=0, http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(api))
    )
    return AnthropicSummarizer(cfg, client=sdk)


TEMPLATE = template_summary(BRIEF, MIXED, 60, Verdict.GO_WITH_CONDITIONS)
RISKS = ["Agrément", "Trésorerie", "Saturation"]


async def test_llm_summary_request_and_text():
    api = FakeAPI(httpx2.Response(200, json=message(" Le projet est favorable sous conditions. ")))
    text = await summarizer(api).summarize(BRIEF, MIXED, 60, Verdict.GO_WITH_CONDITIONS, RISKS)
    assert text == "Le projet est favorable sous conditions."

    body = json.loads(api.requests[0].content)
    assert body["model"] == "claude-sonnet-5-5"
    assert "4 à 6 phrases" in body["system"] and "N'invente aucun chiffre" in body["system"]
    user = body["messages"][0]["content"]
    assert "« Favorable sous conditions »" in user and "Agrément ; Trésorerie" in user and "Saturation" not in user
    assert "Analyse financière (score 60/100)" in user
    assert body["output_config"] == {"effort": "low"} and "output_format" not in body
    assert body["fallbacks"] == "default" and FALLBACK_BETA in api.requests[0].headers["anthropic-beta"]


async def test_api_error_falls_back_to_template(caplog):
    api = FakeAPI(httpx2.Response(500, json={"type": "error", "error": {"type": "api_error", "message": "x"}}))
    with caplog.at_level(logging.WARNING):
        text = await summarizer(api).summarize(BRIEF, MIXED, 60, Verdict.GO_WITH_CONDITIONS, RISKS)
    assert text == TEMPLATE
    assert "using the template" in caplog.text and SECRET not in caplog.text


async def test_refusal_truncation_and_empty_fall_back():
    for response in (message(None, "refusal"), message("Le projet est", "max_tokens"), message("   ")):
        api = FakeAPI(httpx2.Response(200, json=response))
        assert await summarizer(api).summarize(BRIEF, MIXED, 60, Verdict.GO_WITH_CONDITIONS, RISKS) == TEMPLATE


async def test_fallbacks_can_be_disabled():
    api = FakeAPI(httpx2.Response(200, json=message("Texte.")))
    await summarizer(api, llm_fallbacks=False).summarize(BRIEF, MIXED, 60, Verdict.GO_WITH_CONDITIONS, RISKS)
    assert "fallbacks" not in json.loads(api.requests[0].content)


async def test_get_summarizer_modes():
    assert isinstance(get_summarizer(Settings(_env_file=None)), TemplateSummarizer)
    assert isinstance(get_summarizer(Settings(_env_file=None, llm_provider="anthropic")), TemplateSummarizer)
    real = get_summarizer(Settings(_env_file=None, llm_provider="anthropic", anthropic_api_key=SECRET))
    assert isinstance(real, AnthropicSummarizer) and SECRET not in repr(real)
    assert await TemplateSummarizer().summarize(BRIEF, MIXED, 60, Verdict.GO_WITH_CONDITIONS, RISKS) == TEMPLATE
