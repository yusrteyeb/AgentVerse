"""HttpCallbackSender with httpx.MockTransport (no network)."""

import json
import logging

import httpx

from app.config import Settings
from app.gateways import HttpCallbackSender
from app.schemas import AnalysisCallback, Verdict

URL = "http://localhost:8001/projects/p-1/analysis"
PAYLOAD = AnalysisCallback(analysis_id="a-1", status="DONE", overall_score=72, verdict=Verdict.GO, report_id="r-1")


class Server:
    """Returns the queued status codes in order (or raises for an Exception entry)."""

    def __init__(self, *outcomes) -> None:
        self.outcomes = list(outcomes)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return httpx.Response(outcome, json={"detail": "x"} if outcome >= 400 else {"id": "p-1"})


def sender(server: Server) -> HttpCallbackSender:
    settings = Settings(_env_file=None, internal_token="secret-token")
    return HttpCallbackSender(settings, transport=httpx.MockTransport(server), backoff_s=(0.01, 0.02, 0.04))


async def test_patch_with_token_and_body():
    server = Server(200)
    assert await sender(server).send(URL, PAYLOAD) is True
    request = server.requests[0]
    assert request.method == "PATCH" and str(request.url) == URL
    assert request.headers["X-Internal-Token"] == "secret-token"
    assert request.headers["Content-Type"] == "application/json"
    assert json.loads(request.content) == {
        "analysis_id": "a-1", "status": "DONE", "overall_score": 72, "verdict": "GO", "report_id": "r-1", "error": None,
    }


async def test_failed_payload_shape():
    server = Server(200)
    failed = AnalysisCallback(analysis_id="a-2", status="FAILED", error="Analyse incomplète")
    await sender(server).send(URL, failed)
    assert json.loads(server.requests[0].content) == {
        "analysis_id": "a-2", "status": "FAILED", "overall_score": None, "verdict": None, "report_id": None,
        "error": "Analyse incomplète",
    }


async def test_retries_on_503_then_success():
    server = Server(503, 502, 200)
    assert await sender(server).send(URL, PAYLOAD) is True
    assert len(server.requests) == 3


async def test_retries_on_connection_error():
    server = Server(httpx.ConnectError("refused"), httpx.ReadTimeout("slow"), 200)
    assert await sender(server).send(URL, PAYLOAD) is True
    assert len(server.requests) == 3


async def test_gives_up_after_three_retries(caplog):
    server = Server(500, 500, 500, 500)
    with caplog.at_level(logging.WARNING):
        assert await sender(server).send(URL, PAYLOAD) is False
    assert len(server.requests) == 4  # 1 attempt + 3 retries
    assert "giving up" in caplog.text and "secret-token" not in caplog.text


async def test_no_retry_on_4xx():
    for status in (409, 401, 404):
        server = Server(status, 200)
        assert await sender(server).send(URL, PAYLOAD) is False
        assert len(server.requests) == 1


async def test_never_raises():
    class Boom(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            raise RuntimeError("unexpected")

    s = HttpCallbackSender(Settings(_env_file=None), transport=Boom(), backoff_s=(0.01,))
    assert await s.send(URL, PAYLOAD) is False
    assert await HttpCallbackSender(Settings(_env_file=None), backoff_s=(0.01,)).send("not a url", PAYLOAD) is False


async def test_default_backoff_is_1_2_4():
    assert HttpCallbackSender(Settings(_env_file=None)).backoff_s == (1.0, 2.0, 4.0)
