"""Summary metrics, release verdict and run comparison."""
import statistics

from .judge import fmt_ms
from .load import _percentile

TARGETS = {"pass_rate": 95.0, "avg_ms": 3000, "p95_ms": 5000, "error_rate": 1.0}


def compute_metrics(results) -> dict:
    executed = [r for r in results if r.status in ("Pass", "Fail", "Error")]
    passed = sum(1 for r in executed if r.status == "Pass")
    failed = sum(1 for r in executed if r.status == "Fail")
    errors = sum(1 for r in executed if r.status == "Error")
    pass_rate = round(passed / len(executed) * 100, 1) if executed else 0.0

    by_sev = {"High": 0, "Medium": 0, "Low": 0}
    for r in executed:
        if r.status != "Pass":
            by_sev[r.priority if r.priority in by_sev else "Medium"] += 1

    loads = [r.details.get("load") for r in results if r.details and r.details.get("load")]
    avg_ms = p95_ms = error_rate = None
    source = None
    if loads:
        total = sum(l["total"] for l in loads) or 1
        avg_ms = round(sum(l["avg_ms"] * l["total"] for l in loads) / total)
        p95_ms = max(l["p95_ms"] for l in loads)
        error_rate = round(sum(l["failed"] for l in loads) / total * 100, 2)
        source = "load"
    else:
        times = [r.details.get("observations", {}).get("load_time_ms") for r in results if r.details]
        times = [t for t in times if t]
        if times:
            avg_ms = round(statistics.mean(times))
            p95_ms = round(_percentile(times, 0.95))
            source = "page_load"

    targets = [
        {"name": "Pass rate", "value": f"{pass_rate:g}%", "target": "95% or more", "met": pass_rate >= TARGETS["pass_rate"]},
        {"name": "High failures open", "value": str(by_sev["High"]), "target": "0", "met": by_sev["High"] == 0},
    ]
    if avg_ms is not None:
        targets.append({"name": "Average response time", "value": fmt_ms(avg_ms), "target": "Under 3 s",
                        "met": avg_ms < TARGETS["avg_ms"]})
        targets.append({"name": "95th percentile response", "value": fmt_ms(p95_ms), "target": "Under 5 s",
                        "met": p95_ms < TARGETS["p95_ms"]})
    if error_rate is not None:
        targets.append({"name": "Error rate", "value": f"{error_rate:g}%", "target": "Under 1%",
                        "met": error_rate < TARGETS["error_rate"]})
    verdict = "Go" if executed and all(t["met"] for t in targets) else "No-Go"
    return {
        "executed": len(executed), "passed": passed, "failed": failed, "errors": errors,
        "pass_rate": pass_rate, "failed_by_severity": by_sev,
        "avg_response_ms": avg_ms, "p95_response_ms": p95_ms, "error_rate": error_rate,
        "response_source": source, "targets": targets, "verdict": verdict,
        "duration_ms": sum(r.duration_ms or 0 for r in results),
    }


def case_statuses(results) -> dict[str, dict]:
    """Collapse browser/screen combinations to one status per test case ID."""
    out: dict[str, dict] = {}
    for r in results:
        cur = out.setdefault(r.case_id, {"case_id": r.case_id, "scenario": r.scenario, "statuses": []})
        cur["statuses"].append(r.status)
    for v in out.values():
        s = v.pop("statuses")
        v["status"] = "Fail" if "Fail" in s else "Error" if "Error" in s else "Pass"
    return out


def compare_runs(old_results, new_results) -> dict:
    a, b = case_statuses(old_results), case_statuses(new_results)
    fixed, broke, same, added, removed = [], [], [], [], []
    for cid, nb in b.items():
        oa = a.get(cid)
        if not oa:
            added.append(nb)
        elif oa["status"] != "Pass" and nb["status"] == "Pass":
            fixed.append({**nb, "before": oa["status"]})
        elif oa["status"] == "Pass" and nb["status"] != "Pass":
            broke.append({**nb, "before": oa["status"]})
        else:
            same.append({**nb, "before": oa["status"]})
    removed = [v for k, v in a.items() if k not in b]
    return {"fixed": fixed, "broke": broke, "same": same, "added": added, "removed": removed}
