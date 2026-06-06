from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import IdempotencyRecord


@dataclass
class IdempotencyDecision:
    is_replay: bool
    record: IdempotencyRecord | None


def _payload_hash(payload: Any) -> str:
    encoded = jsonable_encoder(payload)
    canonical = json.dumps(encoded, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def begin_idempotency(
    db: Session,
    *,
    key: str | None,
    endpoint: str,
    run_id: int,
    payload: Any,
) -> IdempotencyDecision:
    if not key:
        return IdempotencyDecision(is_replay=False, record=None)

    request_hash = _payload_hash(payload)
    existing = db.scalar(
        select(IdempotencyRecord).where(
            IdempotencyRecord.key == key,
            IdempotencyRecord.endpoint == endpoint,
        )
    )
    if existing:
        if existing.run_id != run_id or existing.request_hash != request_hash:
            raise ApiError(
                status_code=409,
                detail="Idempotency key was already used with a different request.",
                code="idempotency_conflict",
            )
        if existing.resource_ids is None:
            raise ApiError(
                status_code=409,
                detail="Idempotency key exists without a completed result.",
                code="idempotency_incomplete",
            )
        return IdempotencyDecision(is_replay=True, record=existing)

    record = IdempotencyRecord(
        key=key,
        endpoint=endpoint,
        run_id=run_id,
        request_hash=request_hash,
    )
    db.add(record)
    db.flush()
    return IdempotencyDecision(is_replay=False, record=record)

