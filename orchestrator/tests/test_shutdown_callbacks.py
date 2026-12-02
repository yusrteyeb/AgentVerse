"""Regression (CT-06, integration issue "Orchestrator restart cancels running analyses without sending the
callback"): an analysis interrupted by a shutdown or a crash must end FAILED *and* send its callback."""

import time

from fastapi.testclient import TestClient

from app.gateways import LoggingCallbackSender, MockAgentsGateway
from app.main import create_app
from app.runner import CANCELLED_ERROR
from app.schemas import AnalysisStatus, ProjectBrief
from app.store import RESTART_ERROR, AnalysisStore

from .conftest import SAMPLE_BODY, wait_for

SLOW = {n: 30.0 for n in ("financial", "technical", "market", "risk")}  # agents that never answer in time


def test_shutdown_sends_failed_callback(settings):
    callback = LoggingCallbackSender()
    client = TestClient(create_app(settings, agents=MockAgentsGateway(delays=SLOW), callback=callback))
    client.__enter__()
    analysis_id = client.post("/analyses", json=SAMPLE_BODY).json()["analysis_id"]
    wait_for(client, analysis_id, lambda v: v["status"] == "RUNNING")

    started = time.monotonic()
    client.__exit__(None, None, None)  # lifespan shutdown cancels the running analysis
    assert time.monotonic() - started < 5

    assert len(callback.sent) == 1
    url, payload = callback.sent[0]
    assert url == SAMPLE_BODY["callback_url"]
    assert payload.model_dump(mode="json") == {
        "analysis_id": analysis_id, "status": "FAILED", "overall_score": None, "verdict": None,
        "report_id": None, "error": CANCELLED_ERROR,
    }
    view = AnalysisStore(settings.orch_db).get(analysis_id)
    assert view.status is AnalysisStatus.FAILED and view.error == CANCELLED_ERROR


def test_startup_recovery_sends_failed_callbacks(settings):
    # A crash left two analyses PENDING/RUNNING and one DONE in the database.
    store = AnalysisStore(settings.orch_db)
    brief = ProjectBrief.model_validate(SAMPLE_BODY["project"])
    running = store.create("p-1", brief, "http://localhost:8001/projects/p-1/analysis")
    pending = store.create("p-2", brief, "http://localhost:8001/projects/p-2/analysis")
    done = store.create("p-3", brief, "http://localhost:8001/projects/p-3/analysis")
    store.set_status(running, AnalysisStatus.RUNNING)
    store.set_result(done, AnalysisStatus.DONE, None, "r-1", None)
    store.close()

    callback = LoggingCallbackSender()
    with TestClient(create_app(settings, callback=callback)) as client:
        deadline = time.monotonic() + 5
        while len(callback.sent) < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        views = {aid: client.get(f"/analyses/{aid}").json() for aid in (running, pending, done)}

    sent = {payload.analysis_id: (url, payload) for url, payload in callback.sent}
    assert set(sent) == {running, pending}  # the DONE analysis is not re-notified
    for aid, project in ((running, "p-1"), (pending, "p-2")):
        url, payload = sent[aid]
        assert url == f"http://localhost:8001/projects/{project}/analysis"
        assert (payload.status, payload.error) == ("FAILED", RESTART_ERROR)
        assert views[aid]["status"] == "FAILED"
    assert views[done]["status"] == "DONE"
