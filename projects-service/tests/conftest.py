"""Test fixtures: app wired to a fresh in-memory SQLite database per test."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401  (registers tables)
from app.clients.orchestrator import MockOrchestratorClient, get_orchestrator_client
from app.clients.report import get_report_client
from app.db import Base, get_db
from app.main import create_app


@pytest.fixture
def engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,  # one shared connection so the in-memory DB survives
    )
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def session_factory(engine) -> sessionmaker:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.fixture
def db_session(session_factory) -> Iterator[Session]:
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


class FakeClock:
    """Monotonic clock that only moves when a test says so."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def fake_clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def mock_orchestrator(fake_clock) -> MockOrchestratorClient:
    """Per-test mock orchestrator; no automatic callback (tests trigger it explicitly)."""
    return MockOrchestratorClient(clock=fake_clock, on_complete=None)


class FakeReportClient:
    """In-memory Report Service. `fail_with` makes every call raise that exception."""

    def __init__(self) -> None:
        self.reports: dict[str, tuple[str, bytes]] = {}
        self.generated: list[dict] = []
        self.fail_with: Exception | None = None

    def get_report(self, report_id: str) -> tuple[str, bytes]:
        from app.clients.report import ReportNotFound

        if self.fail_with:
            raise self.fail_with
        if report_id not in self.reports:
            raise ReportNotFound(report_id)
        return self.reports[report_id]

    def generate_report(self, payload: dict) -> str:
        if self.fail_with:
            raise self.fail_with
        self.generated.append(payload)
        report_id = f"report-{len(self.generated)}"
        self.reports[report_id] = (f"agentverse-test-{len(self.generated)}.pdf", b"%PDF-1.4 fake")
        return report_id


@pytest.fixture
def fake_reports() -> FakeReportClient:
    return FakeReportClient()


@pytest.fixture
def app(session_factory, mock_orchestrator, fake_reports) -> FastAPI:
    app = create_app()

    def override_get_db() -> Iterator[Session]:
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    # Never touch the process-wide mock (its callback writes to the dev database).
    app.dependency_overrides[get_orchestrator_client] = lambda: mock_orchestrator
    app.dependency_overrides[get_report_client] = lambda: fake_reports
    return app


@pytest.fixture
def client(app) -> Iterator[TestClient]:
    with TestClient(app) as client:
        yield client
