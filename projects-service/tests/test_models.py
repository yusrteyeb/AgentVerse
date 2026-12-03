import uuid
from datetime import UTC

from sqlalchemy import inspect, select

from app.models import Project, ProjectStatus, Verdict


def make_project(**overrides) -> Project:
    data = {
        "title": "Plateforme de micro-crédit",
        "description": "Une application mobile de micro-crédit pour les PME tunisiennes.",
        "sector": "FinTech",
        "target_market": "PME tunisiennes",
        "budget": 50000,
    }
    data.update(overrides)
    return Project(**data)


def test_insert_and_read_project_with_defaults(db_session):
    project = make_project()
    db_session.add(project)
    db_session.commit()

    loaded = db_session.scalars(select(Project)).one()
    assert uuid.UUID(loaded.id).version == 4
    assert loaded.status == ProjectStatus.DRAFT
    assert loaded.currency == "TND"
    assert loaded.horizon_months == 12
    assert loaded.assumptions is None
    assert loaded.analysis_id is None
    assert loaded.report_id is None
    assert loaded.overall_score is None
    assert loaded.verdict is None
    assert loaded.last_error is None
    assert loaded.created_at.tzinfo is not None
    assert loaded.created_at.utcoffset() == UTC.utcoffset(None)


def test_updated_at_changes_on_update(db_session):
    project = make_project()
    db_session.add(project)
    db_session.commit()
    first = project.updated_at

    project.status = ProjectStatus.DONE
    project.verdict = Verdict.GO
    project.overall_score = 75
    db_session.commit()

    db_session.expire_all()
    loaded = db_session.get(Project, project.id)
    assert loaded.status == "DONE"
    assert loaded.verdict == "GO"
    assert loaded.updated_at >= first
    assert loaded.created_at <= loaded.updated_at


def test_indexes_exist(engine):
    names = {index["name"] for index in inspect(engine).get_indexes("projects")}
    assert {"ix_projects_status", "ix_projects_updated_at"} <= names


def test_str_enums():
    assert ProjectStatus("ANALYZING") is ProjectStatus.ANALYZING
    assert Verdict.GO_WITH_CONDITIONS == "GO_WITH_CONDITIONS"
