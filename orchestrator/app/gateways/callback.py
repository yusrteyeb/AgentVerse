"""Callback sender: CallbackSender.send(callback_url, payload) -> bool. Never raises.

`HttpCallbackSender` PATCHes the AnalysisCallback JSON to `callback_url` with `X-Internal-Token`
(ARCHITECTURE §5.1/§5.2): 3 retries with 1 s / 2 s / 4 s backoff on connection errors, timeouts
and 5xx; a 4xx is final (no retry). `LoggingCallbackSender` only logs (tests, offline runs).
"""

from __future__ import annotations

import asyncio
import logging
from typing import Protocol

import httpx

from ..config import Settings
from ..schemas import AnalysisCallback

logger = logging.getLogger(__name__)

BACKOFF_S = (1.0, 2.0, 4.0)
REQUEST_TIMEOUT_S = 10.0


class CallbackSender(Protocol):
    async def send(self, callback_url: str, payload: AnalysisCallback) -> bool:
        """Deliver the callback. Never raises; returns True on success."""
        ...


class LoggingCallbackSender:
    """No-op sender: logs (and records) the callback it would send."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, AnalysisCallback]] = []

    async def send(self, callback_url: str, payload: AnalysisCallback) -> bool:
        self.sent.append((callback_url, payload))
        logger.info("callback (not sent, logging only) PATCH %s %s", callback_url, payload.model_dump_json())
        return True


class HttpCallbackSender:
    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
        backoff_s: tuple[float, ...] = BACKOFF_S,
    ) -> None:
        self._token = settings.internal_token
        self._transport = transport
        self.backoff_s = backoff_s

    async def send(self, callback_url: str, payload: AnalysisCallback) -> bool:
        headers = {"X-Internal-Token": self._token.get_secret_value()}
        body = payload.model_dump(mode="json")
        attempts = len(self.backoff_s) + 1
        try:
            async with httpx.AsyncClient(transport=self._transport, timeout=REQUEST_TIMEOUT_S) as client:
                for attempt in range(1, attempts + 1):
                    problem = await self._attempt(client, callback_url, body, headers)
                    if problem is None:
                        logger.info("callback ok analysis_id=%s status=%s url=%s attempt=%d",
                                    payload.analysis_id, payload.status, callback_url, attempt)
                        return True
                    retryable, reason = problem
                    if not retryable or attempt == attempts:
                        logger.error("callback failed analysis_id=%s url=%s attempt=%d/%d: %s (giving up)",
                                     payload.analysis_id, callback_url, attempt, attempts, reason)
                        return False
                    delay = self.backoff_s[attempt - 1]
                    logger.warning("callback failed analysis_id=%s attempt=%d/%d: %s; retry in %.0f s",
                                   payload.analysis_id, attempt, attempts, reason, delay)
                    await asyncio.sleep(delay)
        except Exception:  # noqa: BLE001 - a callback must never fail the analysis
            logger.exception("callback crashed analysis_id=%s url=%s", payload.analysis_id, callback_url)
        return False

    @staticmethod
    async def _attempt(client: httpx.AsyncClient, url: str, body: dict, headers: dict) -> tuple[bool, str] | None:
        """None on success, else (retryable, reason)."""
        try:
            response = await client.patch(url, json=body, headers=headers)
        except httpx.TransportError as exc:  # connection refused, timeouts, protocol errors
            return True, f"{type(exc).__name__}: {exc}"[:200]
        if response.status_code < 300:
            return None
        reason = f"HTTP {response.status_code}: {response.text[:150]}"
        return response.status_code >= 500, reason


def get_callback_sender(settings: Settings) -> CallbackSender:
    return HttpCallbackSender(settings)
