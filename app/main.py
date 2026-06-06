from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.admin import setup_admin
from app.config import Settings, get_settings
from app.database import create_db_engine, create_session_factory, init_database
from app.deps import get_db
from app.errors import register_error_handlers
from app.routers import competitors, facts, projects, reports, runs


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_database(app.state.engine)
        yield
        app.state.engine.dispose()

    app = FastAPI(
        title="module_db",
        description="Unified Data Hub service for metaproject pipeline state.",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory

    register_error_handlers(app)

    @app.get("/health", tags=["service"])
    async def health(db: Session = Depends(get_db)) -> dict[str, str]:
        db.execute(text("select 1"))
        return {"status": "ok", "db": "ok"}

    app.include_router(projects.router)
    app.include_router(runs.router)
    app.include_router(facts.router)
    app.include_router(competitors.router)
    app.include_router(reports.router)

    setup_admin(app, engine, settings)
    return app


app = create_app()
