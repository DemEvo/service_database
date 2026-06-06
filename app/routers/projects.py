from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.deps import get_db, require_write_token
from app.errors import ApiError
from app.models import Project
from app.schemas import ProjectCreate, ProjectRead


router = APIRouter(prefix="/v1/projects", tags=["projects"])


@router.get("", response_model=list[ProjectRead])
async def list_projects(db: Session = Depends(get_db)) -> list[Project]:
    return list(db.scalars(select(Project).order_by(Project.id)))


@router.post(
    "",
    response_model=ProjectRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_write_token)],
)
async def create_project(
    payload: ProjectCreate,
    response: Response,
    db: Session = Depends(get_db),
) -> Project:
    existing = db.scalar(select(Project).where(Project.slug == payload.slug))
    if existing:
        response.status_code = status.HTTP_200_OK
        return existing

    project = Project(**payload.model_dump())
    db.add(project)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(Project).where(Project.slug == payload.slug))
        if existing:
            response.status_code = status.HTTP_200_OK
            return existing
        raise
    db.refresh(project)
    return project


@router.get("/{project_id}", response_model=ProjectRead)
async def get_project(project_id: int, db: Session = Depends(get_db)) -> Project:
    project = db.get(Project, project_id)
    if not project:
        raise ApiError(status_code=404, detail="Project not found.", code="project_not_found")
    return project
