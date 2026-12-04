"""LLM access for the agents.

`get_llm_client(settings)` returns an `AnthropicLLMClient` when `LLM_PROVIDER=anthropic` and an
API key is configured, else `None`, which means mock mode (deterministic heuristics).

The Anthropic client uses structured outputs: `client.beta.messages.parse(output_format=Model)`
constrains the response to the pydantic model's JSON schema and validates it. Invalid output is
retried once. The beta surface is used only for the server-side refusal fallback
(`fallbacks="default"`); set `LLM_FALLBACKS=false` for a model that does not support it.
"""

from __future__ import annotations

import logging
from typing import Protocol, TypeVar

import anthropic
from pydantic import BaseModel, ValidationError

from .settings import Settings

logger = logging.getLogger(__name__)

M = TypeVar("M", bound=BaseModel)

FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_ATTEMPTS = 2  # first try + one retry on invalid output


class LLMError(Exception):
    """LLM call failed or returned unusable output. The message is short and safe to expose."""


class LLMClient(Protocol):
    model: str

    async def complete_json(self, system: str, user: str, output_model: type[M]) -> M: ...


class AnthropicLLMClient:
    def __init__(self, settings: Settings, client: anthropic.AsyncAnthropic | None = None) -> None:
        self.model = settings.llm_model
        self._max_tokens = settings.llm_max_tokens
        self._effort = settings.llm_effort
        self._fallbacks = settings.llm_fallbacks
        if client is None:
            if settings.anthropic_api_key is None:
                raise ValueError("ANTHROPIC_API_KEY is required for AnthropicLLMClient")
            client = anthropic.AsyncAnthropic(
                api_key=settings.anthropic_api_key.get_secret_value(),
                timeout=settings.llm_timeout_s,
                max_retries=2,  # SDK retries 408/409/429/5xx and connection errors
            )
        self._client = client

    def __repr__(self) -> str:  # never expose the client (and its key) in logs
        return f"AnthropicLLMClient(model={self.model!r})"

    async def complete_json(self, system: str, user: str, output_model: type[M]) -> M:
        kwargs: dict = {
            "model": self.model,
            "max_tokens": self._max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": user}],
            "output_format": output_model,
            "output_config": {"effort": self._effort},
        }
        if self._fallbacks:
            kwargs["betas"] = [FALLBACK_BETA]
            kwargs["fallbacks"] = "default"

        last_problem = "no output"
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                response = await self._client.beta.messages.parse(**kwargs)
            except ValidationError as exc:
                # parse() validates the text against output_model; truncated or off-schema JSON lands here.
                last_problem = f"invalid JSON output ({exc.error_count()} error(s))"
                logger.warning("LLM attempt %d/%d: %s", attempt, MAX_ATTEMPTS, last_problem)
                continue
            except anthropic.APITimeoutError as exc:
                raise LLMError("LLM timeout") from exc
            except anthropic.APIConnectionError as exc:
                raise LLMError("LLM unreachable") from exc
            except anthropic.AuthenticationError as exc:
                raise LLMError("LLM authentication failed") from exc
            except anthropic.RateLimitError as exc:
                raise LLMError("LLM rate limited") from exc
            except anthropic.APIStatusError as exc:
                raise LLMError(f"LLM API error {exc.status_code}") from exc

            if response.stop_reason == "refusal":
                raise LLMError("LLM declined the request")
            if response.stop_reason == "max_tokens":
                last_problem = "output truncated (max_tokens reached)"
                logger.warning("LLM attempt %d/%d: %s", attempt, MAX_ATTEMPTS, last_problem)
                continue
            parsed = response.parsed_output
            if parsed is None:
                last_problem = "no structured output in response"
                logger.warning("LLM attempt %d/%d: %s", attempt, MAX_ATTEMPTS, last_problem)
                continue
            usage = response.usage
            logger.info(
                "LLM ok model=%s in=%s out=%s request_id=%s",
                response.model,
                usage.input_tokens,
                usage.output_tokens,
                getattr(response, "_request_id", None),
            )
            return parsed

        raise LLMError(f"LLM output unusable after {MAX_ATTEMPTS} attempts: {last_problem}")


def get_llm_client(settings: Settings) -> LLMClient | None:
    """AnthropicLLMClient in anthropic mode with a key, else None (mock mode). Logs the mode."""
    if settings.llm_provider == "anthropic":
        key = settings.anthropic_api_key
        if key is not None and key.get_secret_value().strip():
            logger.info("LLM mode: anthropic (model=%s, effort=%s)", settings.llm_model, settings.llm_effort)
            return AnthropicLLMClient(settings)
        logger.warning("LLM_PROVIDER=anthropic but ANTHROPIC_API_KEY is not set; falling back to mock mode")
    logger.info("LLM mode: mock (deterministic heuristics)")
    return None
