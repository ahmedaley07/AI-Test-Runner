from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import current_user
from ..db import get_db
from ..models import Project, Run, TestCase, User
from ..schemas import ProjectIn, ProjectOut, ProjectPatch

router = APIRouter(prefix="/api/projects", tags=["projects"])


def get_project(db: Session, user: User, project_id: int) -> Project:
    p = db.get(Project, project_id)
    if not p or p.user_id != user.id:
        raise HTTPException(404, "Project not found")
    return p


def project_out(db: Session, p: Project) -> ProjectOut:
    out = ProjectOut.model_validate(p)
    out.has_test_password = bool(p.test_password)
    out.case_count = db.scalar(select(func.count(TestCase.id)).where(TestCase.project_id == p.id)) or 0
    last = db.scalar(select(Run).where(Run.project_id == p.id, Run.status.in_(["done", "stopped"]))
                     .order_by(Run.id.desc()).limit(1))
    if last:
        out.last_pass_rate = last.pass_rate
        out.last_run_at = last.finished_at or last.created_at
        out.last_run_id = last.id
    return out


@router.get("", response_model=list[ProjectOut])
def list_projects(db: Session = Depends(get_db), user: User = Depends(current_user)):
    projects = db.scalars(select(Project).where(Project.user_id == user.id).order_by(Project.id)).all()
    return [project_out(db, p) for p in projects]


@router.post("", response_model=ProjectOut)
def create_project(body: ProjectIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    p = Project(user_id=user.id, name=body.name.strip(), url=str(body.url).rstrip("/"), icon=body.icon,
                test_email=body.test_email or None, test_password=body.test_password or None,
                reset_url=body.reset_url or None)
    db.add(p)
    db.commit()
    return project_out(db, p)


@router.get("/{project_id}", response_model=ProjectOut)
def read_project(project_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return project_out(db, get_project(db, user, project_id))


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(project_id: int, body: ProjectPatch, db: Session = Depends(get_db),
                   user: User = Depends(current_user)):
    p = get_project(db, user, project_id)
    data = body.model_dump(exclude_unset=True)
    if "url" in data and data["url"] is not None:
        data["url"] = str(data["url"]).rstrip("/")
    if "test_password" in data and not data["test_password"]:
        data.pop("test_password")  # empty field keeps the saved password
    for k, v in data.items():
        setattr(p, k, v)
    db.commit()
    return project_out(db, p)


@router.delete("/{project_id}")
def delete_project(project_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    db.delete(get_project(db, user, project_id))
    db.commit()
    return {"ok": True}
