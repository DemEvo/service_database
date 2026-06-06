from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Header, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.deps import get_db, require_write_token
from app.errors import ApiError
from app.idempotency import begin_idempotency
from app.models import MarketFact, Run
from app.schemas import MarketFactCreate, MarketFactRead


router = APIRouter(prefix="/v1/runs/{run_id}/facts", tags=["facts"])


def _ensure_run(db: Session, run_id: int) -> None:
    if not db.get(Run, run_id):
        raise ApiError(status_code=404, detail="Run not found.", code="run_not_found")


def _facts_by_ids(db: Session, ids: list[int]) -> list[MarketFact]:
    if not ids:
        return []
    return list(
        db.scalars(select(MarketFact).where(MarketFact.id.in_(ids)).order_by(MarketFact.id))
    )


@router.get("", response_model=list[MarketFactRead])
async def list_facts(run_id: int, db: Session = Depends(get_db)) -> list[MarketFact]:
    _ensure_run(db, run_id)
    return list(
        db.scalars(
            select(MarketFact).where(MarketFact.run_id == run_id).order_by(MarketFact.id)
        )
    )


@router.post(
    "/bulk",
    response_model=list[MarketFactRead],
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_write_token)],
)
async def bulk_create_facts(
    run_id: int,
    payload: Annotated[list[MarketFactCreate], Body(min_length=1)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    db: Session = Depends(get_db),
) -> list[MarketFact]:
    _ensure_run(db, run_id)
    decision = begin_idempotency(
        db,
        key=idempotency_key,
        endpoint="facts.bulk",
        run_id=run_id,
        payload=payload,
    )
    if decision.is_replay and decision.record:
        return _facts_by_ids(db, decision.record.resource_ids or [])

    facts: list[MarketFact] = []
    for item in payload:
        existing = None
        if item.fact_ref:
            existing = db.scalar(
                select(MarketFact).where(
                    MarketFact.run_id == run_id,
                    MarketFact.fact_ref == item.fact_ref,
                )
            )

        values = item.model_dump()
        if existing:
            for field, value in values.items():
                setattr(existing, field, value)
            fact = existing
        else:
            fact = MarketFact(run_id=run_id, **values)
            db.add(fact)
            db.flush()
        facts.append(fact)

    if decision.record:
        decision.record.resource_ids = [fact.id for fact in facts]

    db.commit()
    for fact in facts:
        db.refresh(fact)
    return facts
