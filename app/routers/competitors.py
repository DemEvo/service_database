from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Header, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.deps import get_db, require_write_token
from app.errors import ApiError
from app.idempotency import begin_idempotency
from app.models import Competitor, Run
from app.schemas import CompetitorCreate, CompetitorRead


router = APIRouter(prefix="/v1/runs/{run_id}/competitors", tags=["competitors"])


def _ensure_run(db: Session, run_id: int) -> None:
    if not db.get(Run, run_id):
        raise ApiError(status_code=404, detail="Run not found.", code="run_not_found")


def _competitors_by_ids(db: Session, ids: list[int]) -> list[Competitor]:
    if not ids:
        return []
    return list(
        db.scalars(select(Competitor).where(Competitor.id.in_(ids)).order_by(Competitor.id))
    )


@router.get("", response_model=list[CompetitorRead])
async def list_competitors(
    run_id: int,
    is_aggregator: bool | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[Competitor]:
    _ensure_run(db, run_id)
    query = select(Competitor).where(Competitor.run_id == run_id)
    if is_aggregator is not None:
        query = query.where(Competitor.is_aggregator == is_aggregator)
    return list(db.scalars(query.order_by(Competitor.id)))


@router.post(
    "/bulk",
    response_model=list[CompetitorRead],
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_write_token)],
)
async def bulk_create_competitors(
    run_id: int,
    payload: Annotated[list[CompetitorCreate], Body(min_length=1)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    db: Session = Depends(get_db),
) -> list[Competitor]:
    _ensure_run(db, run_id)
    decision = begin_idempotency(
        db,
        key=idempotency_key,
        endpoint="competitors.bulk",
        run_id=run_id,
        payload=payload,
    )
    if decision.is_replay and decision.record:
        return _competitors_by_ids(db, decision.record.resource_ids or [])

    competitors: list[Competitor] = []
    for item in payload:
        existing = None
        if item.competitor_ref:
            existing = db.scalar(
                select(Competitor).where(
                    Competitor.run_id == run_id,
                    Competitor.competitor_ref == item.competitor_ref,
                )
            )

        values = item.model_dump()
        if existing:
            for field, value in values.items():
                setattr(existing, field, value)
            competitor = existing
        else:
            competitor = Competitor(run_id=run_id, **values)
            db.add(competitor)
            db.flush()
        competitors.append(competitor)

    if decision.record:
        decision.record.resource_ids = [competitor.id for competitor in competitors]

    db.commit()
    for competitor in competitors:
        db.refresh(competitor)
    return competitors
