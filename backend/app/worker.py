"""Test worker: picks queued runs from the database and runs them with the browser robot.

Use it when the website/API is hosted somewhere that cannot run a browser (e.g. Vercel):

    cd backend
    # .env: DATABASE_URL=<the same Postgres URL the live site uses>
    python -m app.worker

Leave it running. Press Start Run on the live site and this machine does the testing;
the live screen, screenshots and report appear on the website.
"""
import asyncio
import logging
import os
import platform
import signal
import time
from datetime import timedelta

from sqlalchemy import select, update

from . import storage
from .config import DATABASE_URL, HEADLESS
from .db import SessionLocal, init_db
from .engine import ai
from .engine.runner import _execute
from .models import Run, now

log = logging.getLogger("worker")
STALE_AFTER = timedelta(seconds=90)
_running = True


def _beat(busy=None):
    storage.set_value("worker", {"at": now().isoformat(), "host": platform.node() or "worker",
                                 "ai_enabled": ai.enabled(), "ai_provider": ai.provider(), "busy": busy, "pid": os.getpid()})


def _reap_stale():
    """Runs whose worker died (no heartbeat for 90 s) are closed as errors."""
    with SessionLocal() as db:
        cutoff = now() - STALE_AFTER
        stale = db.scalars(select(Run).where(Run.status == "running")).all()
        for r in stale:
            if (r.heartbeat_at or r.started_at or r.created_at) < cutoff:
                r.status, r.finished_at = "error", now()
                r.error = "The test worker stopped during this run."
        db.commit()


def _claim() -> int | None:
    with SessionLocal() as db:
        run_id = db.scalar(select(Run.id).where(Run.status == "queued").order_by(Run.id).limit(1))
        if run_id is None:
            return None
        res = db.execute(update(Run).where(Run.id == run_id, Run.status == "queued")
                         .values(status="running", started_at=now(), heartbeat_at=now()))
        db.commit()
        return run_id if res.rowcount == 1 else None


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    init_db()
    db_host = DATABASE_URL.split("@")[-1].split("/")[0] if "@" in DATABASE_URL else DATABASE_URL
    print(f"AI Test Runner worker\n  database: {db_host}\n  step reader: "
          f"{'Claude (' + ai.CLAUDE_MODEL + ')' if ai.enabled() else 'built-in rules (no ANTHROPIC_API_KEY)'}\n"
          f"  browser: {'headless' if HEADLESS else 'visible window'}\nWaiting for runs... (Ctrl+C to quit)")

    def stop(*_):
        global _running
        _running = False
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)

    last_reap = 0.0
    while _running:
        try:
            _beat()
            if time.time() - last_reap > 30:
                _reap_stale()
                last_reap = time.time()
            run_id = _claim()
            if run_id is None:
                time.sleep(2)
                continue
            log.info("Running run #%s", run_id)
            _beat(busy=run_id)
            beat_stop = [False]

            def heartbeat():   # keep "worker online" fresh during long runs
                while not beat_stop[0]:
                    try:
                        _beat(busy=run_id)
                    except Exception:
                        pass
                    time.sleep(5)
            import threading
            t = threading.Thread(target=heartbeat, daemon=True)
            t.start()
            try:
                asyncio.run(_execute(run_id))
            finally:
                beat_stop[0] = True
            log.info("Run #%s finished", run_id)
        except KeyboardInterrupt:
            break
        except Exception as e:   # database hiccup: wait and carry on
            log.warning("worker loop error: %s", e)
            time.sleep(5)
    print("Worker stopped.")


if __name__ == "__main__":
    main()
