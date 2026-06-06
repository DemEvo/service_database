from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models import ReportKind, ReportStatus, RunStatus


class ApiModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ProjectBase(ApiModel):
    slug: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=255)
    raw_idea: str = Field(min_length=1)
    domain: str | None = None
    offering_type: str | None = None
    search_keywords: Any | None = None
    lang_config: Any | None = None


class ProjectCreate(ProjectBase):
    pass


class ProjectRead(ProjectBase):
    id: int
    created_at: datetime


class MarketFactBase(ApiModel):
    fact_ref: str | None = None
    indicator: str = Field(min_length=1, max_length=255)
    value: str = Field(min_length=1, max_length=255)
    unit: str | None = None
    source: str = Field(min_length=1, max_length=255)
    source_url: str | None = None


class MarketFactCreate(MarketFactBase):
    pass


class MarketFactRead(MarketFactBase):
    id: int
    run_id: int
    created_at: datetime


class CompetitorBase(ApiModel):
    competitor_ref: str | None = None
    name: str = Field(min_length=1, max_length=255)
    utp: str = Field(min_length=1)
    pricing_model: str = Field(min_length=1)
    audience: str = Field(min_length=1, max_length=255)
    source_url: str | None = None
    is_aggregator: bool = False


class CompetitorCreate(CompetitorBase):
    pass


class CompetitorRead(CompetitorBase):
    id: int
    run_id: int
    created_at: datetime


class ReportBase(ApiModel):
    kind: ReportKind
    content: str = Field(min_length=1)
    language: str = Field(min_length=1, max_length=32)
    status: ReportStatus = ReportStatus.DRAFT


class ReportCreate(ReportBase):
    pass


class ReportRead(ReportBase):
    id: int
    run_id: int
    created_at: datetime


class RunCreate(ApiModel):
    project_id: int


class RunPatch(ApiModel):
    status: RunStatus | None = None
    current_stage: str | int | None = None
    increment_gatekeeper_retries: bool = False


class RunRead(ApiModel):
    id: int
    project_id: int
    status: RunStatus
    current_stage: str | None
    gatekeeper_retries: int
    started_at: datetime | None
    approved_at: datetime | None
    finished_at: datetime | None
    created_at: datetime


class RunDetail(RunRead):
    project: ProjectRead
    facts: list[MarketFactRead]
    competitors: list[CompetitorRead]
    reports: list[ReportRead]

