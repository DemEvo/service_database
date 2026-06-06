from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Header, Request
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import ApiError


async def get_settings(request: Request) -> Settings:
    return request.app.state.settings


async def get_db(request: Request) -> AsyncGenerator[Session, None]:
    session_factory = request.app.state.session_factory
    db = session_factory()
    try:
        yield db
    finally:
        db.close()


async def require_write_token(
    request: Request,
    x_api_token: Annotated[str | None, Header(alias="X-API-Token")] = None,
) -> None:
    settings: Settings = request.app.state.settings
    if settings.api_token and x_api_token != settings.api_token:
        raise ApiError(status_code=401, detail="Invalid or missing API token.", code="unauthorized")
