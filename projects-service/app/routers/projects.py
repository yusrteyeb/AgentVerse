"""CRUD endpoints for projects (contracts/projects.openapi.yaml)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app import repository
from app.db import get_db
from app.models import Project, ProjectStatus
from app.schemas import ProjectCreate, ProjectList, ProjectOut

router = APIRouter(prefix="/projects", tags=["projects"])

DbSession = Annotated[Session, Depends(get_db)]

NOT_FOUND = "Project not found"
BEING_ANALYZED = "Project is being analyzed"


def get_project_or_404(db: Session, project_id: str) -> Project:
    project = repository.get_project(db, project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    return project


def ensure_not_analyzing(project: Project) -> None:
    if project.status == ProjectStatus.ANALYZING:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=BEING_ANALYZED)


@router.get("", response_model=ProjectList, operation_id="listProjects")
def list_projects(
    db: DbSession,
    status_filter: Annotated[ProjectStatus | None, Query(alias="status")] = None,
    q: Annotated[str | None, Query(description="Case-insensitive search in title and description")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ProjectList:
    items, total = repository.list_projects(db, status=status_filter, q=q, limit=limit, offset=offset)
    return ProjectList(items=[ProjectOut.model_validate(p) for p in items], total=total)


@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED, operation_id="createProject")
def create_project(payload: ProjectCreate, db: DbSession) -> Project:
    return repository.create_project(db, payload)


@router.get("/{id}", response_model=ProjectOut, operation_id="getProject")
def get_project(id: str, db: DbSession) -> Project:
    return get_project_or_404(db, id)


@router.put("/{id}", response_model=ProjectOut, operation_id="updateProject")
def update_project(id: str, payload: ProjectCreate, db: DbSession) -> Project:
    project = get_project_or_404(db, id)
    ensure_not_analyzing(project)
    return repository.update_project(db, project, payload)


@router.delete(
    "/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    operation_id="deleteProject",
)
def delete_project(id: str, db: DbSession) -> Response:
    project = get_project_or_404(db, id)
    ensure_not_analyzing(project)
    repository.delete_project(db, project)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
