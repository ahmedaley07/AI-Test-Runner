"""Run orchestrator: builds the job list, drives the browser robot and load engine,
saves results and keeps a live state that the Live Run screen polls."""
import asyncio
import json
import logging
import threading
import time
import traceback
from pathlib import Path

import httpx

from .. import models
from ..config import FILES_DIR, LOAD_MAX_DURATION, LOAD_MAX_USERS
from ..db import SessionLocal
from . import ai
from .browser import (BROWSER_LABELS, SIZE_LABELS, SIZES, BrowserPool, BrowserUnavailable, Executor,
                      snapshot)
from .interpreter import is_load_case, parse_load, plan_case, repair_plan
from .judge import judge_case, judge_load
from .load import run_load
from .metrics import compute_metrics

log = logging.getLogger("runner")

STOP_EVENTS: dict[int, threading.Event] = {}
LIVE: dict[int, dict] = {}          # run_id -> live state for the Live Run screen
_LOCK = threading.Lock()

SUMMARY_SYSTEM = """You write the summary at the top of a software test report for a tester and a
project manager. In 2-3 short plain-English sentences: say how the site did overall, name what failed
and the most likely cause, and say what to fix first. No markdown, no lists.
Reply with JSON only: {"summary":"..."}"""


def build_jobs(cases, settings: dict) -> list[dict]:
    types = set(settings.get("types") or [])
    if "Performance" in types:
        types.add("Load")
    browsers = [b for b in settings.get("browsers") or ["chrome"] if b in BROWSER_LABELS] or ["chrome"]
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
    STOP_EVENTS[run_id] = threading.Event()
    LIVE[run_id] = {"current": None, "recent": [], "frame": None, "frame_version": 0, "load": None}
    t = threading.Thread(target=lambda: asyncio.run(_execute(run_id)), name=f"run-{run_id}", daemon=True)
    t.start()


def stop_run(run_id: int) -> bool:
    ev = STOP_EVENTS.get(run_id)
    if ev:
        ev.set()
        return True
    return False


def write_summary(project_name: str, results, metrics: dict) -> str:
    bad = [r for r in results if r.status != "Pass"]
    if ai.enabled():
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


async def _execute(run_id: int):
    db = SessionLocal()
    run = db.get(models.Run, run_id)
    project = run.project
    stop = STOP_EVENTS[run_id]
    live = LIVE[run_id]
    run_dir = FILES_DIR / "runs" / str(run_id)
    run_dir.mkdir(parents=True, exist_ok=True)
    frame_path = run_dir / "live.jpg"
    settings = run.settings or {}
    cases = list(project.cases)
    jobs = build_jobs(cases, settings)
    run.total_jobs = len(jobs)
    run.status = "running"
    run.started_at = models.now()
    db.commit()
    secrets = {"email": project.test_email, "password": project.test_password}
    plans: dict[int, dict] = {}

    try:
        async with BrowserPool() as pool:
            for idx, job in enumerate(jobs, start=1):
                if stop.is_set():
                    break
                case = job["case"]
                live["current"] = {
                    "case_id": case.case_id, "scenario": case.scenario, "type": case.type, "kind": job["kind"],
                    "browser": BROWSER_LABELS.get(job.get("browser"), "Load engine" if job["kind"] == "load" else ""),
                    "screen": SIZE_LABELS.get(job.get("size"), ""), "step": "starting", "step_no": 0,
                    "step_total": 0, "url": project.url, "index": idx}
                if project.reset_url:
                    try:
                        async with httpx.AsyncClient(timeout=10, verify=False) as c:
                            await c.get(project.reset_url)
                    except httpx.HTTPError:
                        pass
                t0 = time.perf_counter()
                if job["kind"] == "load":
                    outcome = await _load_job(project, case, settings, live, stop)
                else:
                    outcome = await _browser_job(pool, project, case, job, secrets, plans, live, stop,
                                                 frame_path, run_dir, idx)
                if outcome is None:   # stopped mid-case
                    break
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
                live["recent"].append({"id": res.id, "case_id": res.case_id, "scenario": res.scenario,
                                       "status": res.status, "browser": res.browser, "screen": res.screen,
                                       "duration_ms": res.duration_ms})
        db.refresh(run)
        finalize(db, run)
        run.summary = write_summary(project.name, list(run.results), run.metrics)
        run.status = "stopped" if stop.is_set() else "done"
    except Exception as e:
        log.exception("run %s crashed", run_id)
        db.rollback()
        run = db.get(models.Run, run_id)
        finalize(db, run)
        run.status = "error"
        run.error = f"{type(e).__name__}: {e}"[:1000]
        run.summary = run.summary or "The run stopped because of an internal error: " + run.error
        traceback.print_exc()
    finally:
        run.finished_at = models.now()
        db.commit()
        db.close()
        live["current"] = None
        STOP_EVENTS.pop(run_id, None)


async def _browser_job(pool, project, case, job, secrets, plans, live, stop, frame_path: Path, run_dir: Path, idx):
    w, h = SIZES[job["size"]]
    details: dict = {"browser": job["browser"], "screen": f"{w}x{h}"}
    try:
        ctx, page = await pool.new_page(job["browser"], w, h, mobile=job["size"] == "mobile")
    except BrowserUnavailable as e:
        return {"status": "Error", "reason": str(e), "details": details}
    if job["browser"] in pool.notes:
        details["note"] = pool.notes[job["browser"]]

    async def frame():
        try:
            data = await page.screenshot(type="jpeg", quality=55)
            tmp = frame_path.with_suffix(".tmp")
            tmp.write_bytes(data)
            tmp.replace(frame_path)
            live["frame_version"] += 1
            live["frame"] = f"runs/{frame_path.parent.name}/live.jpg"
            if live["current"]:
                live["current"]["url"] = page.url
        except Exception:
            pass

    async def on_step(text, n, total):
        if text and live["current"]:
            live["current"]["step"] = text
            if n:
                live["current"]["step_no"], live["current"]["step_total"] = n, total
        await frame()

    try:
        resp = await page.goto(project.url, wait_until="domcontentloaded")
        await frame()
        start_snap = await snapshot(page)
        if case.id not in plans:
            plans[case.id] = await asyncio.to_thread(plan_case, case, start_snap, project.url)
        plan = plans[case.id]
        details["actions"] = plan["actions"]
        details["interpreter"] = plan["source"]

        async def repair(done, failed, err, snap):
            return await asyncio.to_thread(repair_plan, case, done, failed, err, snap, project.url)

        ex = Executor(page, project.url, secrets, on_step=on_step, stop_event=stop)
        if resp:
            ex.obs["last_status"] = resp.status
        await ex.run(list(plan["actions"]), repair=repair)
        await page.wait_for_timeout(300)
        obs = await ex.finish()
        await frame()
        shot_name = f"r{idx}.png"
        png = await page.screenshot(type="png")
        (run_dir / shot_name).write_bytes(png)
        jpeg = await page.screenshot(type="jpeg", quality=60)
        verdict = await asyncio.to_thread(judge_case, case, obs, jpeg)
        details["observations"] = {k: v for k, v in obs.items() if k != "page_text"}
        details["page_excerpt"] = obs.get("page_text", "")[:600]
        details["judge"] = verdict.get("by")
        if live["current"]:
            live["current"]["step"] = f"{verdict['status']}: {verdict['reason']}"
        return {"status": verdict["status"], "reason": verdict["reason"],
                "screenshot": f"runs/{run_dir.name}/{shot_name}", "details": details}
    except asyncio.CancelledError:
        return None
    except Exception as e:
        msg = str(e).split("\n")[0][:300]
        shot = None
        try:
            (run_dir / f"r{idx}.png").write_bytes(await page.screenshot(type="png"))
            shot = f"runs/{run_dir.name}/r{idx}.png"
        except Exception:
            pass
        return {"status": "Error", "reason": f"The robot hit a problem: {msg}", "screenshot": shot,
                "details": details}
    finally:
        try:
            await ctx.close()
        except Exception:
            pass


async def _load_job(project, case, settings, live, stop):
    p = parse_load(case, settings.get("load_users") or 100)
    users = int(settings.get("load_users") or p["users"])
    users = max(1, min(users, LOAD_MAX_USERS))
    duration = max(5, min(p["duration_s"], LOAD_MAX_DURATION))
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

    async def on_tick(point, timeline):
        live["load"]["timeline"] = timeline[-300:]
        if live["current"]:
            live["current"]["step"] = (f"{point['users']} users active · {point['rps']} req/s · "
                                       f"avg {point['avg_ms']} ms")

    m = await run_load(url, users, duration, kind=p["kind"], on_tick=on_tick, stop_event=stop)
    if stop.is_set():
        return None
    verdict = judge_load(case, m)
    return {"status": verdict["status"], "reason": verdict["reason"], "screenshot": None,
            "details": {"load": m, "judge": "rules"}}
