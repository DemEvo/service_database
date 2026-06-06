from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.deps import get_db, require_write_token
from app.errors import ApiError
from app.models import Report, Run
from app.schemas import ReportCreate, ReportRead


router = APIRouter(tags=["reports"])


def _ensure_run(db: Session, run_id: int) -> None:
    if not db.get(Run, run_id):
        raise ApiError(status_code=404, detail="Run not found.", code="run_not_found")


@router.get("/v1/runs/{run_id}/reports", response_model=list[ReportRead])
async def list_reports(run_id: int, db: Session = Depends(get_db)) -> list[Report]:
    _ensure_run(db, run_id)
    return list(
        db.scalars(select(Report).where(Report.run_id == run_id).order_by(Report.id))
    )


@router.post(
    "/v1/runs/{run_id}/reports",
    response_model=ReportRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_write_token)],
)
async def create_report(
    run_id: int,
    payload: ReportCreate,
    db: Session = Depends(get_db),
) -> Report:
    _ensure_run(db, run_id)
    report = Report(run_id=run_id, **payload.model_dump())
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


@router.get("/v1/reports/{report_id}/export")
async def export_report(
    report_id: int,
    export_format: str = Query(default="md", alias="format"),
    db: Session = Depends(get_db),
) -> Response:
    if export_format != "md":
        raise ApiError(
            status_code=400,
            detail="Only Markdown export is supported.",
            code="unsupported_export_format",
        )

    report = db.get(Report, report_id)
    if not report:
        raise ApiError(status_code=404, detail="Report not found.", code="report_not_found")

    return Response(
        content=report.content,
        media_type="text/markdown",
        headers={"Content-Disposition": f"attachment; filename=report-{report.id}.md"},
    )
