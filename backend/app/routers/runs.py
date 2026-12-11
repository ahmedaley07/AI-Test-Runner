from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_user
from ..db import get_db
from ..engine import ai
from ..config import LOAD_MAX_DURATION
from ..engine.interpreter import is_load_case, parse_load
from ..engine.metrics import case_statuses, compare_runs
from .. import storage
from ..config import BROWSER_WS_ENDPOINT, RUN_MODE
from ..engine.browser import CLOUD
from ..engine.runner import advance, build_jobs, finalize, serialize_jobs, start_run, stop_run, write_summary
from ..models import now
from ..models import Result, Run, User
from ..report_pdf import build_pdf
from ..schemas import OverrideIn, ResultOut, RunDetail, RunIn, RunOut
from .projects import get_project

router = APIRouter(prefix="/api", tags=["runs"])


def _get_run(db: Session, user: User, run_id: int) -> Run:
    run = db.get(Run, run_id)
    if not run or run.project.user_id != user.id:
        raise HTTPException(404, "Run not found")
    return run


def _run_out(run: Run) -> RunOut:
    out = RunOut.model_validate(run)
    out.case_count = len({r.case_id for r in run.results})
    return out


def worker_info() -> dict:
    """Who runs the tests: this server (local) or a separate worker process (worker mode)."""
    if RUN_MODE in ("local", "cloud"):
        return {"run_mode": RUN_MODE, "worker_online": True, "ai_enabled": ai.enabled(),
                "ai_provider": ai.provider(), "cloud_browser": CLOUD}
    beat = storage.get_value("worker", {}) or {}
    online = False
    try:
        from datetime import datetime
        online = (now() - datetime.fromisoformat(beat["at"])).total_seconds() < 20
    except (KeyError, ValueError, TypeError):
        pass
    return {"run_mode": "worker", "worker_online": online, "ai_enabled": bool(beat.get("ai_enabled")),
            "ai_provider": beat.get("ai_provider") or ("AI" if beat.get("ai_enabled") else "Built-in rules"),
            "cloud_browser": False,
            "worker_name": beat.get("host"), "worker_busy": beat.get("busy")}


@router.get("/status")
def status():
    return worker_info()


@router.get("/ai/check")
def ai_check(user: User = Depends(current_user)):
    """Are the AI keys valid, and how much free quota is left today? (spends no chat requests)"""
    return {"provider": ai.provider(), "keys": ai.check_keys()}


@router.post("/projects/{project_id}/runs/preview")
def preview_run(project_id: int, body: RunIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    project = get_project(db, user, project_id)
    jobs = build_jobs(project.cases, body.model_dump())
    load_jobs = [j for j in jobs if j["kind"] == "load"]
    browser_cases = len({j["case"].id for j in jobs if j["kind"] == "browser"})
    load_secs = sum(min(parse_load(j["case"])["duration_s"], LOAD_MAX_DURATION) for j in load_jobs)
    info = worker_info()
    return {"jobs": len(jobs), "browser_jobs": len(jobs) - len(load_jobs), "load_jobs": len(load_jobs),
            "cases": len({j["case"].id for j in jobs}), "browser_cases": browser_cases,
            "est_seconds": round((len(jobs) - len(load_jobs)) * (8 if info["ai_enabled"] else 4) + load_secs),
            **info,
            "load_case_ids": [c.case_id for c in project.cases if is_load_case(c)]}


@router.post("/projects/{project_id}/runs", response_model=RunOut)
def create_run(project_id: int, body: RunIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    project = get_project(db, user, project_id)
    if not project.cases:
        raise HTTPException(400, "Add test cases before starting a run")
    if not build_jobs(project.cases, body.model_dump()):
        raise HTTPException(400, "No test cases match the selected test types")
    if RUN_MODE == "cloud" and not BROWSER_WS_ENDPOINT:
        raise HTTPException(400, "No cloud browser is configured on the server (BROWSERLESS_TOKEN)")
    busy = db.scalar(select(Run).where(Run.project_id == project_id, Run.status.in_(["queued", "running"])))
    if busy:
        raise HTTPException(409, f"Run #{busy.id} is still running for this project")
    jobs = build_jobs(project.cases, body.model_dump())
    run = Run(project_id=project_id, settings={**body.model_dump(), "jobs": serialize_jobs(jobs)},
              status="queued", total_jobs=len(jobs))
    db.add(run)
    db.commit()
    start_run(run.id)
    return _run_out(run)


@router.get("/projects/{project_id}/runs", response_model=list[RunOut])
def list_runs(project_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    project = get_project(db, user, project_id)
    return [_run_out(r) for r in project.runs]


@router.get("/runs/compare")
def compare(a: int, b: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    ra, rb = _get_run(db, user, a), _get_run(db, user, b)
    old, new = (ra, rb) if ra.id < rb.id else (rb, ra)
    diff = compare_runs(old.results, new.results)
    return {"old": _run_out(old), "new": _run_out(new), "delta": round(new.pass_rate - old.pass_rate, 1), **diff}


@router.get("/runs/{run_id}", response_model=RunDetail)
def read_run(run_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    run = _get_run(db, user, run_id)
    out = RunDetail.model_validate(run)
    out.case_count = len(case_statuses(run.results))
    out.project_name, out.project_url = run.project.name, run.project.url
    return out


@router.get("/runs/{run_id}/live")
def live(run_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    run = _get_run(db, user, run_id)
    state = run.live or {}
    recent = [{"id": r.id, "case_id": r.case_id, "scenario": r.scenario, "status": r.status,
               "browser": r.browser, "screen": r.screen, "duration_ms": r.duration_ms} for r in run.results]
    return {"id": run.id, "status": run.status, "project_id": run.project_id, "project_name": run.project.name,
            "settings": run.settings, "total": run.total_jobs, "done": run.done_jobs, "passed": run.passed,
            "failed": run.failed, "errors": run.errors, "current": state.get("current"),
            "frame": state.get("frame"), "frame_version": state.get("frame_version", 0),
            "load": state.get("load"), "results": recent, "error": run.error, **worker_info()}


@router.post("/runs/{run_id}/advance")
async def advance_run(run_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """cloud mode: run the next test of this run (the Live Run page calls this in a loop)."""
    _get_run(db, user, run_id)
    if RUN_MODE != "cloud":
        raise HTTPException(400, "Only used in cloud mode")
    try:
        status = await advance(run_id)
    except Exception as e:
        raise HTTPException(500, f"Test failed to run: {type(e).__name__}: {str(e)[:200]}")
    return {"status": status}


@router.post("/runs/{run_id}/stop")
def stop(run_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    run = _get_run(db, user, run_id)
    if run.status not in ("queued", "running"):
        return {"ok": False, "status": run.status}
    if run.status == "queued" and RUN_MODE != "cloud":   # nobody picked it up yet
        run.status, run.finished_at = "stopped", now()
        db.commit()
    else:
        stop_run(run_id)
    return {"ok": True}


@router.post("/runs/{run_id}/rerun", response_model=RunOut)
def rerun(run_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Regression: run the same suite again with the same settings."""
    old = _get_run(db, user, run_id)
    s = {k: v for k, v in (old.settings or {}).items() if k != "jobs"}
    return create_run(old.project_id, RunIn(**s), db, user)


@router.delete("/runs/{run_id}")
def delete_run(run_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    run = _get_run(db, user, run_id)
    if run.status in ("queued", "running"):
        raise HTTPException(409, "Stop the run first")
    db.delete(run)
    db.commit()
    storage.delete_prefix(f"runs/{run_id}/")
    return {"ok": True}


@router.patch("/results/{result_id}", response_model=ResultOut)
def override(result_id: int, body: OverrideIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Tester override after checking the screenshot (fallback when the AI misreads a step)."""
    res = db.get(Result, result_id)
    if not res or res.run.project.user_id != user.id:
        raise HTTPException(404, "Result not found")
    if res.status != body.status:
        res.details = {**(res.details or {}), "original": {"status": res.status, "reason": res.reason}}
        res.status = body.status
        res.overridden = True
    if body.reason:
        res.reason = body.reason
    db.flush()
    run = res.run
    if run.status not in ("queued", "running"):
        finalize(db, run)
    db.commit()
    return res


@router.post("/runs/{run_id}/summary", response_model=RunOut)
def regenerate_summary(run_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    run = _get_run(db, user, run_id)
    finalize(db, run)
    run.summary = write_summary(run.project.name, list(run.results), run.metrics)
    db.commit()
    return _run_out(run)


@router.get("/runs/{run_id}/pdf")
def export_pdf(run_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    run = _get_run(db, user, run_id)
    pdf = build_pdf(run, run.project, list(run.results), author=user.name)
    name = f"test-report-{run.project.name.lower().replace(' ', '-')}-run{run.id}.pdf"
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})
