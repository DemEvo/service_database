from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.deps import get_db, require_write_token
from app.errors import ApiError
from app.models import Project, Run, RunStatus
from app.schemas import RunCreate, RunDetail, RunPatch, RunRead


router = APIRouter(prefix="/v1/runs", tags=["runs"])


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _get_run(db: Session, run_id: int) -> Run:
    run = db.get(Run, run_id)
    if not run:
        raise ApiError(status_code=404, detail="Run not found.", code="run_not_found")
    return run


def _apply_status(run: Run, status_value: RunStatus) -> None:
    run.status = status_value
    timestamp = _now()

    if status_value == RunStatus.RUNNING and run.started_at is None:
        run.started_at = timestamp
    if status_value == RunStatus.APPROVED and run.approved_at is None:
        run.approved_at = timestamp
    if status_value in {RunStatus.REJECTED, RunStatus.DONE, RunStatus.FAILED}:
        run.finished_at = timestamp


@router.post(
    "",
    response_model=RunRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_write_token)],
)
async def create_run(payload: RunCreate, db: Session = Depends(get_db)) -> Run:
    project = db.get(Project, payload.project_id)
    if not project:
        raise ApiError(status_code=404, detail="Project not found.", code="project_not_found")

    run = Run(project_id=payload.project_id, status=RunStatus.PENDING, current_stage="0")
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


@router.get("/{run_id}", response_model=RunDetail)
async def get_run(run_id: int, db: Session = Depends(get_db)) -> Run:
    run = db.scalar(
        select(Run)
        .options(
            selectinload(Run.project),
            selectinload(Run.facts),
            selectinload(Run.competitors),
            selectinload(Run.reports),
        )
        .where(Run.id == run_id)
    )
    if not run:
        raise ApiError(status_code=404, detail="Run not found.", code="run_not_found")
    return run


@router.patch(
    "/{run_id}",
    response_model=RunRead,
    dependencies=[Depends(require_write_token)],
)
async def patch_run(run_id: int, payload: RunPatch, db: Session = Depends(get_db)) -> Run:
    run = _get_run(db, run_id)

    if payload.current_stage is not None:
        run.current_stage = str(payload.current_stage)
    if payload.increment_gatekeeper_retries:
        run.gatekeeper_retries += 1
    if payload.status is not None:
        _apply_status(run, payload.status)

    db.commit()
    db.refresh(run)
    return run


@router.post(
    "/{run_id}/approve",
    response_model=RunRead,
    dependencies=[Depends(require_write_token)],
)
async def approve_run(run_id: int, db: Session = Depends(get_db)) -> Run:
    run = _get_run(db, run_id)
    if run.status != RunStatus.AWAITING_APPROVAL:
        raise ApiError(
            status_code=409,
            detail="Run must be awaiting approval before it can be approved.",
            code="invalid_run_transition",
        )

    _apply_status(run, RunStatus.APPROVED)
    db.commit()
    db.refresh(run)
    return run


@router.post(
    "/{run_id}/reject",
    response_model=RunRead,
    dependencies=[Depends(require_write_token)],
)
async def reject_run(run_id: int, db: Session = Depends(get_db)) -> Run:
    run = _get_run(db, run_id)
    if run.status in {RunStatus.DONE, RunStatus.FAILED}:
        raise ApiError(
            status_code=409,
            detail="Finished runs cannot be rejected.",
            code="invalid_run_transition",
        )

    _apply_status(run, RunStatus.REJECTED)
    db.commit()
    db.refresh(run)
    return run
