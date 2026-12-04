from datetime import UTC, datetime

from app.storage import ReportStorage, report_file_name, slugify


def test_slugify_ascii_only():
    assert slugify("Épicerie en ligne à Sfax !") == "epicerie-en-ligne-a-sfax"
    assert slugify("  AgriTech 2.0 — Drones & Capteurs  ") == "agritech-2-0-drones-capteurs"
    assert slugify("!!!") == "projet"
    assert slugify("مشروع") == "projet"
    assert len(slugify("a" * 200)) == 60


def test_report_file_name_pattern():
    when = datetime(2026, 12, 1, 23, 59, tzinfo=UTC)
    assert report_file_name("Drone agricole", when) == "agentverse-drone-agricole-20261201.pdf"


def test_save_is_idempotent_per_analysis(tmp_path):
    storage = ReportStorage(tmp_path / "reports", tmp_path / "db" / "reports.db")
    first = storage.save("a-1", "p-1", "Titre", b"%PDF-first")
    second = storage.save("a-1", "p-1", "Titre", b"%PDF-second-longer")
    assert second.report_id == first.report_id
    assert second.size_bytes == len(b"%PDF-second-longer")
    assert second.created_at >= first.created_at
    assert storage.read_pdf(storage.get(first.report_id)) == b"%PDF-second-longer"
    assert [r.report_id for r in storage.list_for_project("p-1")] == [first.report_id]
    assert not list((tmp_path / "reports").glob("*.tmp"))


def test_metadata_survives_restart(tmp_path):
    first = ReportStorage(tmp_path / "r", tmp_path / "r.db").save("a-1", "p-1", "Titre", b"%PDF")
    reopened = ReportStorage(tmp_path / "r", tmp_path / "r.db")
    assert reopened.get(first.report_id) == first


def test_missing_file_reads_as_none(tmp_path):
    storage = ReportStorage(tmp_path / "r", tmp_path / "r.db")
    record = storage.save("a-1", "p-1", "Titre", b"%PDF")
    (tmp_path / "r" / f"{record.report_id}.pdf").unlink()
    assert storage.read_pdf(record) is None
