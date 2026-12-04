"""Database access for projects. Routers never build queries themselves."""

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import Project, ProjectStatus, utcnow
from app.schemas import ProjectCreate


def list_projects(
    db: Session,
    *,
    status: ProjectStatus | None = None,
    q: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Project], int]:
    """Filtered page of projects (updated_at desc) and the total matching count."""
    conditions = []
    if status is not None:
        conditions.append(Project.status == status.value)
    if q and q.strip():
        needle = q.strip().lower()
        conditions.append(
            or_(
                func.lower(Project.title).contains(needle, autoescape=True),
                func.lower(Project.description).contains(needle, autoescape=True),
            )
        )

    total = db.scalar(select(func.count()).select_from(Project).where(*conditions)) or 0
    items = db.scalars(
        select(Project)
        .where(*conditions)
        .order_by(Project.updated_at.desc(), Project.created_at.desc(), Project.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return list(items), total


def get_project(db: Session, project_id: str) -> Project | None:
    return db.get(Project, project_id)


def create_project(db: Session, data: ProjectCreate) -> Project:
    project = Project(**data.model_dump(), status=ProjectStatus.DRAFT.value)
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


def update_project(db: Session, project: Project, data: ProjectCreate) -> Project:
    """Full replace of the editable fields; status/analysis fields are never touched."""
    for field, value in data.model_dump().items():
        setattr(project, field, value)
    project.updated_at = utcnow()
    db.commit()
    db.refresh(project)
    return project


def delete_project(db: Session, project: Project) -> None:
    db.delete(project)
    db.commit()
