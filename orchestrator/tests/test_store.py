import threading

from app.schemas import AgentResult, AgentStatus, AnalysisStatus, ProjectBrief
from app.store import RESTART_ERROR, AnalysisStore

from .conftest import SAMPLE_BODY

BRIEF = ProjectBrief.model_validate(SAMPLE_BODY["project"])


def test_create_and_get(tmp_path):
    store = AnalysisStore(str(tmp_path / "db" / "orch.db"))
    analysis_id = store.create("p-1", BRIEF, "http://localhost:8001/projects/p-1/analysis")
    view = store.get(analysis_id)
    assert view.status is AnalysisStatus.PENDING and view.project_id == "p-1"
    assert all(getattr(view.agents, n).status is AgentStatus.PENDING for n in ("financial", "technical", "market", "risk"))
    brief, project_id, url = store.get_project(analysis_id)
    assert brief == BRIEF and project_id == "p-1" and url.endswith("/analysis")


def test_restart_recovery_marks_running_failed(tmp_path):
    path = str(tmp_path / "orch.db")
    store = AnalysisStore(path)
    pending = store.create("p-1", BRIEF, "http://x/cb")
    running = store.create("p-1", BRIEF, "http://x/cb")
    done = store.create("p-1", BRIEF, "http://x/cb")
    store.set_status(running, AnalysisStatus.RUNNING)
    store.set_result(done, AnalysisStatus.DONE, None, "r-1", None)
    store.close()

    restarted = AnalysisStore(path)
    assert sorted(restarted.recover_interrupted()) == sorted([pending, running])
    assert restarted.recover_interrupted() == []  # nothing left to recover
    for analysis_id in (pending, running):
        view = restarted.get(analysis_id)
        assert view.status is AnalysisStatus.FAILED and view.error == RESTART_ERROR
    assert restarted.get(done).status is AnalysisStatus.DONE and restarted.get(done).report_id == "r-1"


def test_concurrent_agent_updates_are_not_lost(tmp_path):
    store = AnalysisStore(str(tmp_path / "orch.db"))
    analysis_id = store.create("p-1", BRIEF, "http://x/cb")
    names = ("financial", "technical", "market", "risk")

    def worker(name: str) -> None:
        for score in range(50):
            store.update_agent(analysis_id, name, AgentResult(agent=name, status=AgentStatus.OK, score=score))

    threads = [threading.Thread(target=worker, args=(n,)) for n in names]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    view = store.get(analysis_id)
    assert all(getattr(view.agents, n).score == 49 for n in names)
