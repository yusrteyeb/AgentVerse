"""SQLite job store for analyses.

One connection shared behind a lock: every method is a short transaction, so it is safe to call
from the event loop and from worker threads, and each update is atomic.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path

from .config import AGENT_NAMES
from .schemas import (
    AgentResult,
    AgentsResults,
    AnalysisStatus,
    AnalysisSummary,
    AnalysisView,
    ProjectBrief,
    Synthesis,
)

RESTART_ERROR = "Interrompue par un redémarrage du service"

SCHEMA = """
CREATE TABLE IF NOT EXISTS analyses (
    id             TEXT PRIMARY KEY,
    project_id     TEXT NOT NULL,
    status         TEXT NOT NULL,
    project_json   TEXT NOT NULL,
    callback_url   TEXT NOT NULL,
    agents_json    TEXT NOT NULL,
    synthesis_json TEXT,
    report_id      TEXT,
    error          TEXT,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_analyses_project ON analyses (project_id, created_at);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class AnalysisNotFound(KeyError):
    pass


class AnalysisStore:
    def __init__(self, path: str) -> None:
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL" if path != ":memory:" else "PRAGMA journal_mode=MEMORY")
            self._conn.executescript(SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ------------------------------------------------------------------ lifecycle

    def recover_interrupted(self) -> list[str]:
        """Mark PENDING / RUNNING analyses as FAILED (called at startup). Returns their ids."""
        active = (AnalysisStatus.PENDING.value, AnalysisStatus.RUNNING.value)
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                ids = [r["id"] for r in self._conn.execute("SELECT id FROM analyses WHERE status IN (?, ?)", active)]
                self._conn.execute(
                    "UPDATE analyses SET status = ?, error = ?, updated_at = ? WHERE status IN (?, ?)",
                    (AnalysisStatus.FAILED.value, RESTART_ERROR, _now(), *active),
                )
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
        return ids

    # ------------------------------------------------------------------ writes

    def create(self, project_id: str, project: ProjectBrief, callback_url: str) -> str:
        analysis_id = str(uuid.uuid4())
        agents = {name: AgentResult(agent=name).model_dump(mode="json") for name in AGENT_NAMES}
        now = _now()
        with self._lock:
            self._conn.execute(
                "INSERT INTO analyses (id, project_id, status, project_json, callback_url, agents_json, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (analysis_id, project_id, AnalysisStatus.PENDING.value, project.model_dump_json(),
                 callback_url, json.dumps(agents), now, now),
            )
        return analysis_id

    def update_agent(self, analysis_id: str, agent_name: str, result: AgentResult) -> None:
        """Replace one agent's result atomically (read-modify-write inside one transaction)."""
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                row = self._conn.execute("SELECT agents_json FROM analyses WHERE id = ?", (analysis_id,)).fetchone()
                if row is None:
                    raise AnalysisNotFound(analysis_id)
                agents = json.loads(row["agents_json"])
                agents[agent_name] = result.model_dump(mode="json")
                self._conn.execute(
                    "UPDATE analyses SET agents_json = ?, updated_at = ? WHERE id = ?",
                    (json.dumps(agents), _now(), analysis_id),
                )
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise

    def set_status(self, analysis_id: str, status: AnalysisStatus, error: str | None = None) -> None:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE analyses SET status = ?, error = COALESCE(?, error), updated_at = ? WHERE id = ?",
                (status.value, error, _now(), analysis_id),
            )
        if cur.rowcount == 0:
            raise AnalysisNotFound(analysis_id)

    def set_result(
        self,
        analysis_id: str,
        status: AnalysisStatus,
        synthesis: Synthesis | None,
        report_id: str | None,
        error: str | None,
    ) -> None:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE analyses SET status = ?, synthesis_json = ?, report_id = ?, error = ?, updated_at = ? "
                "WHERE id = ?",
                (status.value, synthesis.model_dump_json() if synthesis else None, report_id, error, _now(),
                 analysis_id),
            )
        if cur.rowcount == 0:
            raise AnalysisNotFound(analysis_id)

    # ------------------------------------------------------------------ reads

    def _row(self, analysis_id: str) -> sqlite3.Row:
        with self._lock:
            row = self._conn.execute("SELECT * FROM analyses WHERE id = ?", (analysis_id,)).fetchone()
        if row is None:
            raise AnalysisNotFound(analysis_id)
        return row

    def get(self, analysis_id: str) -> AnalysisView:
        row = self._row(analysis_id)
        return AnalysisView(
            analysis_id=row["id"],
            project_id=row["project_id"],
            status=row["status"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            agents=AgentsResults.model_validate(json.loads(row["agents_json"])),
            synthesis=Synthesis.model_validate_json(row["synthesis_json"]) if row["synthesis_json"] else None,
            report_id=row["report_id"],
            error=row["error"],
        )

    def get_project(self, analysis_id: str) -> tuple[ProjectBrief, str, str]:
        """(brief, project_id, callback_url) of an analysis."""
        row = self._row(analysis_id)
        return ProjectBrief.model_validate_json(row["project_json"]), row["project_id"], row["callback_url"]

    def list_analyses(self, project_id: str | None = None) -> list[AnalysisSummary]:
        query = "SELECT id, project_id, status, created_at FROM analyses"
        params: tuple = ()
        if project_id is not None:
            query += " WHERE project_id = ?"
            params = (project_id,)
        with self._lock:
            rows = self._conn.execute(query + " ORDER BY created_at DESC", params).fetchall()
        return [
            AnalysisSummary(analysis_id=r["id"], project_id=r["project_id"], status=r["status"], created_at=r["created_at"])
            for r in rows
        ]

    def list_by_project(self, project_id: str) -> list[AnalysisSummary]:
        return self.list_analyses(project_id)
