import re
import secrets
import time

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import importer
from ..auth import current_user
from ..db import get_db
from ..models import TestCase, User
from ..schemas import CaseIn, CaseOut, CasePatch, ImportCommitIn
from .projects import get_project

router = APIRouter(prefix="/api", tags=["test cases"])

# parsed uploads waiting for the tester to confirm the column mapping
_PENDING: dict[str, dict] = {}


def _next_case_id(db: Session, project_id: int) -> str:
    ids = db.scalars(select(TestCase.case_id).where(TestCase.project_id == project_id)).all()
    nums = [int(m.group(1)) for i in ids if (m := re.search(r"(\d+)$", i or ""))]
    return f"TC-{(max(nums) + 1 if nums else 1):02d}"


def _get_case(db: Session, user: User, case_pk: int) -> TestCase:
    c = db.get(TestCase, case_pk)
    if not c or c.project.user_id != user.id:
        raise HTTPException(404, "Test case not found")
    return c


@router.get("/projects/{project_id}/cases", response_model=list[CaseOut])
def list_cases(project_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return get_project(db, user, project_id).cases


@router.post("/projects/{project_id}/cases", response_model=CaseOut)
def create_case(project_id: int, body: CaseIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    get_project(db, user, project_id)
    pos = (db.scalar(select(func.max(TestCase.position)).where(TestCase.project_id == project_id)) or 0) + 1
    c = TestCase(project_id=project_id, case_id=body.case_id or _next_case_id(db, project_id),
                 scenario=body.scenario, steps=body.steps, expected=body.expected,
                 type=importer.normalize_type(body.type), priority=importer.normalize_priority(body.priority),
                 position=pos)
    db.add(c)
    db.commit()
    return c


@router.patch("/cases/{case_pk}", response_model=CaseOut)
def update_case(case_pk: int, body: CasePatch, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c = _get_case(db, user, case_pk)
    data = body.model_dump(exclude_unset=True)
    if "type" in data:
        data["type"] = importer.normalize_type(data["type"])
    if "priority" in data:
        data["priority"] = importer.normalize_priority(data["priority"])
    for k, v in data.items():
        if v is not None:
            setattr(c, k, v)
    db.commit()
    return c


@router.delete("/cases/{case_pk}")
def delete_case(case_pk: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    db.delete(_get_case(db, user, case_pk))
    db.commit()
    return {"ok": True}


@router.post("/projects/{project_id}/import/preview")
async def import_preview(project_id: int, file: UploadFile = File(...), db: Session = Depends(get_db),
                         user: User = Depends(current_user)):
    get_project(db, user, project_id)
    data = await file.read()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(400, "File is larger than 5 MB")
    try:
        headers, rows = importer.parse_file(file.filename or "", data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception:
        raise HTTPException(400, "Could not read this file. Save it as .xlsx or .csv and try again.")
    # drop stale uploads (older than 30 min)
    for k in [k for k, v in _PENDING.items() if time.time() - v["at"] > 1800]:
        _PENDING.pop(k, None)
    token = secrets.token_urlsafe(16)
    _PENDING[token] = {"project_id": project_id, "user_id": user.id, "rows": rows, "at": time.time()}
    return {"token": token, "filename": file.filename, "headers": headers, "row_count": len(rows),
            "sample": rows[:5], "mapping": importer.guess_mapping(headers), "fields": importer.FIELDS}


@router.post("/projects/{project_id}/import/commit", response_model=list[CaseOut])
def import_commit(project_id: int, body: ImportCommitIn, db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    project = get_project(db, user, project_id)
    pending = _PENDING.get(body.token)
    if not pending or pending["project_id"] != project_id or pending["user_id"] != user.id:
        raise HTTPException(400, "Upload expired, please choose the file again")
    if not body.mapping.get("scenario") and not body.mapping.get("steps"):
        raise HTTPException(400, "Map at least the Scenario or Steps column")
    if body.replace:
        for c in list(project.cases):
            db.delete(c)
        db.flush()
    start_pos = (db.scalar(select(func.max(TestCase.position)).where(TestCase.project_id == project_id)) or 0)
    existing = 0 if body.replace else len(project.cases)
    items = importer.apply_mapping(pending["rows"], body.mapping, start_index=existing + 1)
    created = []
    for i, item in enumerate(items, start=1):
        c = TestCase(project_id=project_id, position=start_pos + i, **item)
        db.add(c)
        created.append(c)
    db.commit()
    _PENDING.pop(body.token, None)
    return created


@router.get("/template")
def download_template(format: str = "xlsx"):
    if format == "csv":
        return Response(importer.template_csv(), media_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="test_cases_template.csv"'})
    return Response(importer.template_xlsx(),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="test_cases_template.xlsx"'})
