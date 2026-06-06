from __future__ import annotations

from sqlalchemy import Engine
from starlette.requests import Request

from app.config import Settings
from app.models import Competitor, MarketFact, Project, Report, Run


def setup_admin(app, engine: Engine, settings: Settings) -> None:
    try:
        from sqladmin import Admin, ModelView
        from sqladmin.authentication import AuthenticationBackend
    except ImportError:
        return

    class AdminAuth(AuthenticationBackend):
        def __init__(self, secret_key: str, settings: Settings) -> None:
            super().__init__(secret_key=secret_key)
            self.settings = settings

        async def login(self, request: Request) -> bool:
            form = await request.form()
            username = form.get("username")
            password = form.get("password")
            if username == self.settings.admin_username and password == self.settings.admin_password:
                request.session.update({"authenticated": True})
                return True
            return False

        async def logout(self, request: Request) -> bool:
            request.session.clear()
            return True

        async def authenticate(self, request: Request) -> bool:
            return bool(request.session.get("authenticated"))

    class ProjectAdmin(ModelView, model=Project):
        column_list = [Project.id, Project.slug, Project.title, Project.domain, Project.created_at]
        column_searchable_list = [Project.slug, Project.title, Project.domain]
        column_sortable_list = [Project.id, Project.slug, Project.created_at]

    class RunAdmin(ModelView, model=Run):
        column_list = [
            Run.id,
            Run.project_id,
            Run.status,
            Run.current_stage,
            Run.gatekeeper_retries,
            Run.created_at,
        ]
        column_sortable_list = [Run.id, Run.status, Run.created_at]

    class MarketFactAdmin(ModelView, model=MarketFact):
        column_list = [
            MarketFact.id,
            MarketFact.run_id,
            MarketFact.fact_ref,
            MarketFact.indicator,
            MarketFact.value,
            MarketFact.source,
        ]
        column_searchable_list = [MarketFact.fact_ref, MarketFact.indicator, MarketFact.source]

    class CompetitorAdmin(ModelView, model=Competitor):
        column_list = [
            Competitor.id,
            Competitor.run_id,
            Competitor.competitor_ref,
            Competitor.name,
            Competitor.is_aggregator,
        ]
        column_searchable_list = [Competitor.competitor_ref, Competitor.name, Competitor.audience]

    class ReportAdmin(ModelView, model=Report):
        column_list = [Report.id, Report.run_id, Report.kind, Report.language, Report.status]
        column_sortable_list = [Report.id, Report.kind, Report.status]

    admin = Admin(
        app,
        engine,
        authentication_backend=AdminAuth(
            secret_key=settings.admin_secret_key,
            settings=settings,
        ),
    )
    admin.add_view(ProjectAdmin)
    admin.add_view(RunAdmin)
    admin.add_view(MarketFactAdmin)
    admin.add_view(CompetitorAdmin)
    admin.add_view(ReportAdmin)

