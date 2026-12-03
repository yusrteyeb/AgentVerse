"""Report metadata in SQLite + PDF files on disk (REPORTS_DIR/<report_id>.pdf)."""

import os
import re
import sqlite3
import threading
import unicodedata
import uuid
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS reports (
    report_id   TEXT PRIMARY KEY,
    analysis_id TEXT NOT NULL UNIQUE,
    project_id  TEXT NOT NULL,
    file_name   TEXT NOT NULL,
    size_bytes  INTEGER NOT NULL,
    created_at  TEXT NOT NULL,
    path        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_reports_project_id ON reports(project_id);
"""


@dataclass(frozen=True)
class ReportRecord:
    report_id: str
    analysis_id: str
    project_id: str
    file_name: str
    size_bytes: int
    created_at: datetime
    path: str


def slugify(text: str, max_length: int = 60) -> str:
    """ASCII-only slug: 'Épicerie en ligne !' -> 'epicerie-en-ligne'."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    return slug[:max_length].rstrip("-") or "projet"


def report_file_name(title: str, when: datetime) -> str:
    """ARCHITECTURE §5.4: agentverse-<slug-of-title>-<yyyyMMdd>.pdf"""
    return f"agentverse-{slugify(title)}-{when.strftime('%Y%m%d')}.pdf"


class ReportStorage:
    def __init__(self, reports_dir: str | Path, db_path: str | Path):
        self.reports_dir = Path(reports_dir)
        self.db_path = Path(db_path)
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with closing(self._connect()) as db, db:
            db.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.db_path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def _record(row: sqlite3.Row) -> ReportRecord:
        return ReportRecord(
            report_id=row["report_id"],
            analysis_id=row["analysis_id"],
            project_id=row["project_id"],
            file_name=row["file_name"],
            size_bytes=row["size_bytes"],
            created_at=datetime.fromisoformat(row["created_at"]),
            path=row["path"],
        )

    def save(self, analysis_id: str, project_id: str, project_title: str, pdf: bytes) -> ReportRecord:
        """Store the PDF. Idempotent per analysis_id: same report_id, file overwritten, metadata refreshed."""
        now = datetime.now(UTC)
        with self._lock, closing(self._connect()) as db, db:
            row = db.execute("SELECT report_id FROM reports WHERE analysis_id = ?", (analysis_id,)).fetchone()
            report_id = row["report_id"] if row else str(uuid.uuid4())
            path = self.reports_dir / f"{report_id}.pdf"
            tmp = path.with_suffix(".pdf.tmp")
            tmp.write_bytes(pdf)
            os.replace(tmp, path)  # atomic overwrite
            record = ReportRecord(
                report_id=report_id,
                analysis_id=analysis_id,
                project_id=project_id,
                file_name=report_file_name(project_title, now),
                size_bytes=len(pdf),
                created_at=now,
                path=str(path),
            )
            db.execute(
                """
                INSERT INTO reports (report_id, analysis_id, project_id, file_name, size_bytes, created_at, path)
                VALUES (:report_id, :analysis_id, :project_id, :file_name, :size_bytes, :created_at, :path)
                ON CONFLICT(analysis_id) DO UPDATE SET
                    project_id = excluded.project_id, file_name = excluded.file_name,
                    size_bytes = excluded.size_bytes, created_at = excluded.created_at, path = excluded.path
                """,
                {**record.__dict__, "created_at": now.isoformat()},
            )
        return record

    def get(self, report_id: str) -> ReportRecord | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM reports WHERE report_id = ?", (report_id,)).fetchone()
        return self._record(row) if row else None

    def read_pdf(self, record: ReportRecord) -> bytes | None:
        path = Path(record.path)
        return path.read_bytes() if path.is_file() else None

    def list_for_project(self, project_id: str) -> list[ReportRecord]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT * FROM reports WHERE project_id = ? ORDER BY created_at DESC, report_id", (project_id,)
            ).fetchall()
        return [self._record(row) for row in rows]
