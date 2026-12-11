"""Run orchestrator: builds the job list, drives the browser robot and load engine,
saves results and keeps a live state that the Live Run screen polls."""
import asyncio
import json
import logging
import threading
import time
import traceback

import httpx

from datetime import timedelta

from sqlalchemy import or_, update

from .. import models, storage
from ..config import LOAD_MAX_DURATION, LOAD_MAX_USERS, RUN_MODE
from ..db import SessionLocal
from . import ai
from .browser import (BROWSER_LABELS, CLOUD, CLOUD_BROWSERS, SIZE_LABELS, SIZES, BrowserPool, BrowserUnavailable, Executor,
                      evaluate_checks,
                      snapshot)
from .interpreter import is_load_case, parse_load, plan_case, plan_hash, repair_plan
from .judge import judge_case, judge_load
from .load import run_load
from .metrics import compute_metrics

log = logging.getLogger("runner")

STOP_EVENTS: dict[int, threading.Event] = {}
LIVE_EVERY = 0.7   # seconds between live-state writes to the database

SUMMARY_SYSTEM = """You write the summary at the top of a software test report for a tester and a
project manager. In 2-3 short plain-English sentences: say how the site did overall, name what failed
and the most likely cause, and say what to fix first. No markdown, no lists.
Reply with JSON only: {"summary":"..."}"""


def build_jobs(cases, settings: dict) -> list[dict]:
    types = set(settings.get("types") or [])
    if "Performance" in types:
        types.add("Load")
    browsers = [b for b in settings.get("browsers") or ["chrome"] if b in BROWSER_LABELS] or ["chrome"]
    if CLOUD:
        browsers = [b for b in browsers if b in CLOUD_BROWSERS] or ["chrome"]
    sizes = [s for s in settings.get("sizes") or ["desktop"] if s in SIZES] or ["desktop"]
    jobs = []
    for c in cases:
        if types and c.type not in types and not (c.type == "Regression"):
            continue
        if is_load_case(c):
            jobs.append({"kind": "load", "case": c})
        else:
            for b in browsers:
                for s in sizes:
                    jobs.append({"kind": "browser", "case": c, "browser": b, "size": s})
    return jobs


def start_run(run_id: int):
    """local mode: run in a background thread here. worker mode: leave it queued for app.worker."""
    if RUN_MODE != "local":
        return
    t = threading.Thread(target=lambda: asyncio.run(_execute(run_id)), name=f"run-{run_id}", daemon=True)
    t.start()


def stop_run(run_id: int) -> None:
    ev = STOP_EVENTS.get(run_id)
    if ev:
        ev.set()
    with SessionLocal() as db:   # the worker (maybe on another machine) watches this flag
        db.execute(update(models.Run).where(models.Run.id == run_id).values(stop_requested=True))
        db.commit()


class LiveState(dict):
    """Live Run screen state, written to runs.live (throttled) so any server can read it."""

    def __init__(self, run_id: int, initial: dict | None = None):
        super().__init__(current=None, frame=None, frame_version=0, load=None)
        if initial:
            self.update({k: initial.get(k) for k in ("frame", "frame_version") if initial.get(k) is not None})
        self.run_id = run_id
        self._last = 0.0

    def push(self, force: bool = False):
        if not force and time.monotonic() - self._last < LIVE_EVERY:
            return
        self._last = time.monotonic()
        try:
            with SessionLocal() as db:
                db.execute(update(models.Run).where(models.Run.id == self.run_id)
                           .values(live=json.loads(json.dumps(dict(self), default=str)),
                                   heartbeat_at=models.now()))
                db.commit()
        except Exception as e:   # live view is best effort
            log.warning("live update failed: %s", e)


async def _watch_stop(run_id: int, stop: threading.Event):
    while not stop.is_set():
        await asyncio.sleep(2)
        try:
            with SessionLocal() as db:
                run = db.get(models.Run, run_id)
                if run is None or run.stop_requested:
                    stop.set()
        except Exception:
            pass


def write_summary(project_name: str, results, metrics: dict) -> str:
    bad = [r for r in results if r.status != "Pass"]
    if ai.enabled() and bad:   # an all-pass run needs no AI request
        payload = {"site": project_name, "pass_rate": metrics["pass_rate"], "executed": metrics["executed"],
                   "failed_by_severity": metrics["failed_by_severity"], "verdict": metrics["verdict"],
                   "failures": [{"id": r.case_id, "scenario": r.scenario, "priority": r.priority,
                                 "browser": r.browser, "screen": r.screen, "status": r.status,
                                 "reason": r.reason} for r in bad[:20]]}
        data = ai.ask_json(SUMMARY_SYSTEM, json.dumps(payload), max_tokens=300)
        if isinstance(data, dict) and data.get("summary"):
            return str(data["summary"])[:1200]
    if not metrics["executed"]:
        return "No test cases were executed."
    if not bad:
        return (f"Every one of the {metrics['executed']} test runs passed. "
                f"The site is ready to release on these checks; re-run the suite after the next change.")
    seen, parts = set(), []
    for r in sorted(bad, key=lambda r: {"High": 0, "Medium": 1, "Low": 2}.get(r.priority, 1)):
        if r.case_id in seen:
            continue
        seen.add(r.case_id)
        parts.append(f"{r.case_id} {r.scenario} ({r.reason.rstrip('.')})")
        if len(parts) == 3:
            break
    lead = "Most of the site works well. " if metrics["pass_rate"] >= 75 else ""
    return (f"{lead}{len(seen)} test case{'s' if len(seen) != 1 else ''} did not pass: {'; '.join(parts)}. "
            f"Fix the {'High-priority ' if metrics['failed_by_severity']['High'] else ''}failures first, "
            f"then run the tests again.")


def finalize(db, run) -> None:
    results = list(run.results)
    m = compute_metrics(results)
    run.passed, run.failed, run.errors = m["passed"], m["failed"], m["errors"]
    run.pass_rate = m["pass_rate"]
    run.verdict = m["verdict"]
    run.metrics = m


def serialize_jobs(jobs: list[dict]) -> list[dict]:
    return [{"case": j["case"].id, "kind": j["kind"], "browser": j.get("browser"), "size": j.get("size")}
            for j in jobs]


def _jobs_for(run) -> list[dict]:
    """The run's job list (saved at creation, so editing cases mid-run changes nothing)."""
    cases = {c.id: c for c in run.project.cases}
    saved = (run.settings or {}).get("jobs")
    if saved is None:   # runs created before job lists were saved
        return build_jobs(list(cases.values()), run.settings or {})
    return [{**j, "case": cases[j["case"]]} for j in saved if j["case"] in cases]


def _start(db, run, jobs):
    if run.status != "running" or not run.started_at:
        run.status = "running"
        run.started_at = run.started_at or models.now()
    run.total_jobs = len(jobs)
    db.commit()


def _finish(db, run, stopped: bool):
    db.refresh(run)
    finalize(db, run)
    run.summary = write_summary(run.project.name, list(run.results), run.metrics)
    run.status = "stopped" if stopped else "done"
    run.finished_at = models.now()
    run.live = {**(run.live or {}), "current": None}
    db.commit()


async def _run_job(db, run, idx: int, job: dict, pool, live, stop):
    """Run job number idx (1-based) and save its Result. Returns None when stopped mid-way."""
    project = run.project
    case = job["case"]
    live["current"] = {
        "case_id": case.case_id, "scenario": case.scenario, "type": case.type, "kind": job["kind"],
        "browser": BROWSER_LABELS.get(job.get("browser"), "Load engine" if job["kind"] == "load" else ""),
        "screen": SIZE_LABELS.get(job.get("size"), ""), "step": "starting", "step_no": 0,
        "step_total": 0, "url": project.url, "index": idx}
    live.push(force=True)
    if project.reset_url:
        try:
            async with httpx.AsyncClient(timeout=10, verify=False) as c:
                await c.get(project.reset_url)
        except httpx.HTTPError:
            pass
    t0 = time.perf_counter()
    run_dir = f"runs/{run.id}"
    if job["kind"] == "load":
        outcome = await _load_job(project, case, run.settings or {}, live, stop)
    else:
        secrets = {"email": project.test_email, "password": project.test_password}
        outcome = await _browser_job(pool, project, case, job, secrets, live, stop,
                                     f"{run_dir}/live.jpg", run_dir, idx)
    if outcome is None:
        return None
    res = models.Result(
        run_id=run.id, test_case_id=case.id, case_id=case.case_id, scenario=case.scenario,
        type=case.type, priority=case.priority,
        browser=BROWSER_LABELS.get(job.get("browser"), "") if job["kind"] == "browser" else "Load engine",
        screen=SIZE_LABELS.get(job.get("size"), "") if job["kind"] == "browser" else "",
        status=outcome["status"], reason=outcome["reason"], screenshot=outcome.get("screenshot"),
        duration_ms=round((time.perf_counter() - t0) * 1000), details=outcome.get("details", {}))
    db.add(res)
    run.done_jobs = idx
    run.passed += res.status == "Pass"
    run.failed += res.status == "Fail"
    run.errors += res.status == "Error"
    db.commit()
    return res


async def _execute(run_id: int):
    """local / worker mode: run every job of the run in this process."""
    db = SessionLocal()
    run = db.get(models.Run, run_id)
    stop = STOP_EVENTS.setdefault(run_id, threading.Event())
    if run.stop_requested:
        stop.set()
    live = LiveState(run_id)
    watcher = asyncio.create_task(_watch_stop(run_id, stop))
    jobs = _jobs_for(run)
    _start(db, run, jobs)
    try:
        async with BrowserPool() as pool:
            for idx, job in enumerate(jobs, start=1):
                if idx <= run.done_jobs:
                    continue
                if stop.is_set() or await _run_job(db, run, idx, job, pool, live, stop) is None:
                    break
        _finish(db, run, stop.is_set())
    except Exception as e:
        log.exception("run %s crashed", run_id)
        db.rollback()
        run = db.get(models.Run, run_id)
        finalize(db, run)
        run.status = "error"
        run.error = f"{type(e).__name__}: {e}"[:1000]
        run.summary = run.summary or "The run stopped because of an internal error: " + run.error
        run.finished_at = models.now()
        db.commit()
        traceback.print_exc()
    finally:
        db.close()
        watcher.cancel()
        live["current"] = None
        live.push(force=True)
        STOP_EVENTS.pop(run_id, None)


LOCK_SECONDS = 330


async def advance(run_id: int) -> str:
    """cloud mode: run the next job of a run (one test per HTTP request).

    The open Live Run page keeps calling this until the run is finished, so no
    long-running process is needed. Returns the run status afterwards, or "busy"."""
    db = SessionLocal()
    try:
        now = models.now()
        stale = now - timedelta(seconds=40)
        claimed = db.execute(
            update(models.Run)
            .where(models.Run.id == run_id, models.Run.status.in_(["queued", "running"]),
                   or_(models.Run.lock_until.is_(None), models.Run.lock_until < now,
                       models.Run.heartbeat_at.is_(None), models.Run.heartbeat_at < stale))
            .values(lock_until=now + timedelta(seconds=LOCK_SECONDS), heartbeat_at=now)).rowcount
        db.commit()
        run = db.get(models.Run, run_id)
        if not claimed:
            return "busy" if run and run.status in ("queued", "running") else (run.status if run else "gone")
        jobs = _jobs_for(run)
        _start(db, run, jobs)
        stop = threading.Event()
        idx = run.done_jobs + 1
        try:
            if run.stop_requested or idx > len(jobs):
                _finish(db, run, stopped=bool(run.stop_requested) and idx <= len(jobs))
                return run.status
            live = LiveState(run_id, run.live)
            watcher = asyncio.create_task(_watch_stop(run_id, stop))
            try:
                async with BrowserPool() as pool:
                    res = await _run_job(db, run, idx, jobs[idx - 1], pool, live, stop)
            finally:
                watcher.cancel()
            db.refresh(run)
            if run.error:   # an earlier attempt failed but this one worked
                run.error = ""
                db.commit()
            if res is None or run.stop_requested:
                _finish(db, run, stopped=True)
            elif run.done_jobs >= len(jobs):
                _finish(db, run, stopped=False)
            return run.status
        except Exception as e:
            log.exception("advance %s failed", run_id)
            db.rollback()
            run = db.get(models.Run, run_id)
            run.error = f"Test {idx}: {type(e).__name__}: {e}"[:1000]
            db.commit()
            raise
        finally:
            db.execute(update(models.Run).where(models.Run.id == run_id).values(lock_until=None))
            db.commit()
    finally:
        db.close()


async def _browser_job(pool, project, case, job, secrets, live, stop, frame_path: str, run_dir: str, idx):
    w, h = SIZES[job["size"]]
    details: dict = {"browser": job["browser"], "screen": f"{w}x{h}"}
    try:
        ctx, page = await pool.new_page(job["browser"], w, h, mobile=job["size"] == "mobile")
    except BrowserUnavailable as e:
        return {"status": "Error", "reason": str(e), "details": details}
    if job["browser"] in pool.notes:
        details["note"] = pool.notes[job["browser"]]

    last_frame = [0.0]

    async def frame(force: bool = False):
        if not force and time.monotonic() - last_frame[0] < LIVE_EVERY:
            return
        last_frame[0] = time.monotonic()
        try:
            data = await page.screenshot(type="jpeg", quality=50)
            await asyncio.to_thread(storage.save_file, frame_path, data)
            live["frame_version"] += 1
            live["frame"] = frame_path
            if live["current"]:
                live["current"]["url"] = page.url
            live.push(force=True)
        except Exception:
            pass

    async def on_step(text, n, total):
        if text and live["current"]:
            live["current"]["step"] = text
            if n:
                live["current"]["step_no"], live["current"]["step_total"] = n, total
        await frame()
        live.push()

    try:
        resp = await page.goto(project.url, wait_until="domcontentloaded")
        await frame(force=True)
        start_snap = await snapshot(page)
        plan = await _get_plan(case, start_snap, project.url, live)
        details["actions"] = plan["actions"]
        details["checks"] = plan.get("checks") or []
        details["interpreter"] = plan["source"]
        if plan.get("model"):
            details["model"] = plan["model"]

        async def repair(done, failed, err, snap):
            return await asyncio.to_thread(repair_plan, case, done, failed, err, snap, project.url)

        ex = Executor(page, project.url, secrets, on_step=on_step, stop_event=stop)
        if resp:
            ex.obs["last_status"] = resp.status
        await ex.run(list(plan["actions"]), repair=repair)
        await page.wait_for_timeout(300)
        obs = await ex.finish()
        await frame(force=True)
        shot = f"{run_dir}/r{idx}.jpg"
        await asyncio.to_thread(storage.save_file, shot, await page.screenshot(type="jpeg", quality=80))
        if plan.get("checks"):
            checks = await evaluate_checks(page, plan["checks"], obs)
            details["check_results"] = checks
            verdict = verdict_from_checks(checks, obs)
        else:
            jpeg = await page.screenshot(type="jpeg", quality=60)
            verdict = await asyncio.to_thread(judge_case, case, obs, jpeg)
        details["observations"] = {k: v for k, v in obs.items() if k not in ("page_text", "page_text_full")}
        details["page_excerpt"] = obs.get("page_text", "")[:600]
        details["judge"] = verdict.get("by")
        if live["current"]:
            live["current"]["step"] = f"{verdict['status']}: {verdict['reason']}"
        return {"status": verdict["status"], "reason": verdict["reason"],
                "screenshot": shot, "details": details}
    except asyncio.CancelledError:
        return None
    except Exception as e:
        msg = str(e).split("\n")[0][:300]
        shot = None
        try:
            shot = f"{run_dir}/r{idx}.jpg"
            await asyncio.to_thread(storage.save_file, shot, await page.screenshot(type="jpeg", quality=80))
        except Exception:
            shot = None
        return {"status": "Error", "reason": f"The robot hit a problem: {msg}", "screenshot": shot,
                "details": details}
    finally:
        try:
            await ctx.close()
        except Exception:
            pass


_RULE_PLANS: dict[tuple, dict] = {}


async def _get_plan(case, snap, base_url, live) -> dict:
    """AI plans are saved on the test case, so a case costs one AI request until its text changes."""
    h = plan_hash(case, base_url)
    cached = case.ai_plan if isinstance(case.ai_plan, dict) else None
    if cached and cached.get("hash") == h and cached.get("plan"):
        return cached["plan"]
    key = (case.id, h)
    if key in _RULE_PLANS:
        return _RULE_PLANS[key]
    shared = await asyncio.to_thread(_shared_plan, base_url, h)   # same text already read elsewhere
    if shared:
        await asyncio.to_thread(_save_plan, case.id, h, shared)
        case.ai_plan = {"hash": h, "plan": shared}
        return shared
    if live.get("current") and ai.enabled():
        live["current"]["step"] = "AI is reading the steps"
        live.push(force=True)
    plan = await asyncio.to_thread(plan_case, case, snap, base_url)
    if plan["source"] == "ai":
        await asyncio.to_thread(_save_plan, case.id, h, plan)
        case.ai_plan = {"hash": h, "plan": plan}
    else:
        _RULE_PLANS[key] = plan
    return plan


def _save_plan(case_pk: int, h: str, plan: dict):
    with SessionLocal() as s2:
        s2.execute(update(models.TestCase).where(models.TestCase.id == case_pk)
                   .values(ai_plan={"hash": h, "plan": plan}))
        s2.commit()


def _shared_plan(base_url: str, h: str) -> dict | None:
    """An AI plan saved on any test case with identical text for the same site."""
    from sqlalchemy import select
    with SessionLocal() as s2:
        rows = s2.execute(select(models.TestCase.ai_plan).join(models.Project)
                          .where(models.Project.url == base_url, models.TestCase.ai_plan.is_not(None))).all()
    for (p,) in rows:
        if isinstance(p, dict) and p.get("hash") == h and p.get("plan"):
            return p["plan"]
    return None


def verdict_from_checks(checks: list[dict], obs: dict) -> dict:
    failed_steps = obs.get("failed_actions") or []
    bad = [c for c in checks if not c["ok"]]
    if failed_steps and bad:
        fa = failed_steps[0]
        return {"status": "Error", "by": "checks",
                "reason": f"The robot could not finish the steps: {fa['action']} ({fa['error']})."}
    if bad:
        c = bad[0]
        return {"status": "Fail", "by": "checks", "reason": f"Expected {c['description']}, but {c['detail']}."}
    passed = "; ".join(c["description"] for c in checks[:3])
    if len(checks) == 1:
        return {"status": "Pass", "by": "checks", "reason": f"Check passed: {passed}."}
    return {"status": "Pass", "by": "checks", "reason": f"All {len(checks)} checks passed: {passed}."}


async def _load_job(project, case, settings, live, stop):
    p = parse_load(case, settings.get("load_users") or 100)
    users = int(settings.get("load_users") or p["users"])
    users = max(1, min(users, LOAD_MAX_USERS))
    duration = max(5, min(p["duration_s"], LOAD_MAX_DURATION, 45 if RUN_MODE == "cloud" else 10 ** 6))
    base = project.url.rstrip("/")
    url = base + p["path"] if p["path"] else base
    if p["path"]:
        try:   # make sure the guessed page exists, otherwise test the base URL
            async with httpx.AsyncClient(timeout=10, verify=False, follow_redirects=True) as c:
                if (await c.get(url)).status_code >= 400:
                    url = base
        except httpx.HTTPError:
            url = base
    live["load"] = {"users": users, "duration_s": duration, "url": url, "timeline": []}
    if live["current"]:
        live["current"].update(step=f"sending {users} users to {url} for {duration} s", url=url)
    live.push(force=True)

    async def on_tick(point, timeline):
        live["load"]["timeline"] = timeline[-300:]
        if live["current"]:
            live["current"]["step"] = (f"{point['users']} users active · {point['rps']} req/s · "
                                       f"avg {point['avg_ms']} ms")
        await asyncio.to_thread(live.push, True)

    m = await run_load(url, users, duration, kind=p["kind"], on_tick=on_tick, stop_event=stop)
    if stop.is_set():
        return None
    verdict = judge_load(case, m)
    return {"status": verdict["status"], "reason": verdict["reason"], "screenshot": None,
            "details": {"load": m, "judge": "rules"}}
