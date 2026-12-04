"""PDF download: GET /projects/{id}/report (SOAP GetReport on the Report Service)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.clients.report import ReportClient, ReportNotFound, ReportServiceError, get_report_client
from app.db import get_db
from app.routers.projects import get_project_or_404

router = APIRouter(prefix="/projects", tags=["report"])

DbSession = Annotated[Session, Depends(get_db)]
Reports = Annotated[ReportClient, Depends(get_report_client)]


def content_disposition(file_name: str) -> str:
    safe = "".join(ch for ch in file_name if ch.isprintable() and ch not in '"\\/') or "rapport.pdf"
    return f'attachment; filename="{safe}"'


@router.get(
    "/{id}/report",
    operation_id="downloadProjectReport",
    response_class=Response,
    responses={200: {"description": "PDF report", "content": {"application/pdf": {}}}},
)
def download_project_report(id: str, db: DbSession, reports: Reports) -> Response:
    project = get_project_or_404(db, id)
    if not project.report_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No report for this project")
    try:
        file_name, content = reports.get_report(project.report_id)
    except ReportNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found") from None
    except ReportServiceError:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Report service unavailable") from None
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": content_disposition(file_name)},
    )
