"""Lightweight load engine: many virtual users with plain HTTP requests, no browser.

One browser equals one user, so load tests use async HTTP instead. 50-250 users run
fine on a laptop; for 500+ users use load/locustfile.py on a cloud VM.
"""
import asyncio
import random
import statistics
import time

import httpx


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    values = sorted(values)
    k = (len(values) - 1) * p
    f, c = int(k), min(int(k) + 1, len(values) - 1)
    return values[f] + (values[c] - values[f]) * (k - f)


async def run_load(url: str, users: int, duration_s: int, kind: str = "load", on_tick=None,
                   stop_event=None, think_time=(0.5, 1.5)) -> dict:
    """Run virtual users against url. on_tick(timeline_point) is awaited every second."""
    samples: list[tuple[float, float, bool]] = []   # (second, latency_ms, ok)
    status_counts: dict[str, int] = {}
    start = time.perf_counter()
    end = start + duration_s
    active = 0
    # ramp up: spread user start over the first 20% (spike: all at once)
    ramp = 0 if kind == "spike" else min(10.0, duration_s * 0.2)

    limits = httpx.Limits(max_connections=users, max_keepalive_connections=users)
    async with httpx.AsyncClient(timeout=15.0, limits=limits, follow_redirects=True, verify=False,
                                 headers={"User-Agent": "AI-Test-Runner-LoadEngine/1.0"}) as client:

        async def user(n: int):
            nonlocal active
            await asyncio.sleep(ramp * n / max(users, 1))
            active += 1
            try:
                while time.perf_counter() < end and not (stop_event and stop_event.is_set()):
                    t0 = time.perf_counter()
                    ok = False
                    try:
                        r = await client.get(url)
                        ok = r.status_code < 400
                        key = str(r.status_code)
                    except httpx.HTTPError as e:
                        key = type(e).__name__
                    t1 = time.perf_counter()
                    samples.append((t1 - start, (t1 - t0) * 1000, ok))
                    status_counts[key] = status_counts.get(key, 0) + 1
                    await asyncio.sleep(random.uniform(*think_time))
            finally:
                active -= 1

        timeline: list[dict] = []

        async def ticker():
            last = 0
            sec = 0
            while time.perf_counter() < end + 1 and not (stop_event and stop_event.is_set()):
                await asyncio.sleep(1)
                sec += 1
                window = samples[last:]
                last = len(samples)
                lat = [s[1] for s in window]
                point = {"t": sec, "users": active, "rps": len(window),
                         "avg_ms": round(statistics.mean(lat)) if lat else 0,
                         "errors": sum(1 for s in window if not s[2])}
                timeline.append(point)
                if on_tick:
                    await on_tick(point, timeline)
                if active == 0 and time.perf_counter() > start + ramp + 1:
                    break

        tick_task = asyncio.create_task(ticker())
        await asyncio.gather(*(user(i) for i in range(users)))
        tick_task.cancel()
        try:
            await tick_task
        except asyncio.CancelledError:
            pass

    lat = [s[1] for s in samples]
    total = len(samples)
    failed = sum(1 for s in samples if not s[2])
    elapsed = max(time.perf_counter() - start, 0.001)
    return {
        "url": url, "users": users, "duration_s": duration_s, "kind": kind,
        "total": total, "failed": failed,
        "error_rate": round(failed / total * 100, 2) if total else 0.0,
        "avg_ms": round(statistics.mean(lat)) if lat else 0,
        "p95_ms": round(_percentile(lat, 0.95)) if lat else 0,
        "max_ms": round(max(lat)) if lat else 0,
        "rps": round(total / elapsed, 1),
        "status_counts": status_counts,
        "timeline": timeline,
    }
