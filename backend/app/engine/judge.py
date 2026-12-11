"""Decides Pass / Fail by comparing what happened with the expected result."""
import json
import re

from . import ai

JUDGE_SYSTEM = """You are the result checker of AI Test Runner, a QA robot.
You get a manual test case, what the browser robot observed while running it, and a screenshot
of the final page. Compare what actually happened with the EXPECTED RESULT and decide.
- "Pass" only if the expected behaviour clearly happened.
- "Fail" if the expected behaviour did not happen (this is a defect in the website).
- "Error" only if the robot itself could not carry out the steps, so nothing can be concluded.
Reply with JSON only:
{"status":"Pass"|"Fail"|"Error","reason":"<one short plain-English sentence a tester can act on>"}"""

ERROR_WORDS = re.compile(r"\b(invalid|incorrect|wrong|error|failed|not (?:valid|match|recogni[sz]ed)|"
                         r"try again|denied|doesn't match|does not match)\b", re.I)


def fmt_ms(ms) -> str:
    return f"{ms:.0f} ms" if ms < 1000 else f"{ms / 1000:.2f} s"


def _num(rx: str, text: str):
    m = re.search(rx, text, re.I)
    return float(m.group(1)) if m else None


def rule_judge(case, obs: dict) -> dict:
    """Keyword-based judge used without an API key (and passed to Claude as a hint)."""
    exp = (case.expected or "").lower()
    text = (obs.get("page_text") or "").lower()
    url = (obs.get("final_url") or "").lower()
    checks: list[tuple[bool, str, str]] = []   # (ok, pass_reason, fail_reason)

    if obs.get("failed_actions") and not any(k in exp for k in ("lock", "denied", "403")):
        fa = obs["failed_actions"][0]
        return {"status": "Error", "reason": f"The robot could not finish the steps: {fa['action']} ({fa['error']})."}

    on_dashboard = "dashboard" in url or "dashboard" in text[:400]
    if "dashboard" in exp or "logged in" in exp or "home page opens" in exp:
        checks.append((on_dashboard, "User reached the dashboard.", "The dashboard did not open after signing in."))
    if "required" in exp:
        checks.append(("required" in text, "Required-field messages were shown.",
                       "No required-field message appeared for the empty fields."))
    if "lock" in exp:
        checks.append(("lock" in text, "The account was locked after repeated wrong passwords.",
                       "No account-locked message appeared after repeated wrong passwords."))
    elif "error" in exp and "no error details" not in exp:
        checks.append((bool(ERROR_WORDS.search(text)), "An error message appeared.", "No error message was shown."))
    if "no login" in exp or "login fails" in exp or "not logged" in exp:
        checks.append((not on_dashboard, "Login was blocked.", "The robot got logged in, but login should have failed."))
    if "no error details" in exp or "safely" in exp or "escaped" in exp or "rejected" in exp:
        leaks = obs.get("error_leaks") or []
        checks.append((not leaks, "No database or server error details were exposed.",
                       f"The page exposed internal error details: {', '.join(leaks)}."))
    if "script" in exp or "cleaned" in exp or "sanitized" in exp or "sanitised" in exp:
        d = obs.get("dialogs") or []
        checks.append((not d, "The script text was shown as plain text and did not run.",
                       f"The injected script ran in the browser ({d[0] if d else ''})."))
    if "403" in exp or "denied" in exp or "redirect" in exp:
        st = obs.get("last_status")
        ok = st in (401, 403, 404) or "denied" in text or "forbidden" in text or "login" in url
        checks.append((ok, f"Access was blocked (status {st}).",
                       f"Another user's private page opened (status {st}) instead of access denied."))
    secs = _num(r"under\s+(\d+(?:\.\d+)?)\s*(?:s|sec|secs|seconds?)\b", exp)
    if secs is not None and obs.get("load_time_ms") is not None:
        lt = obs["load_time_ms"]
        checks.append((lt < secs * 1000, f"Page loaded in {fmt_ms(lt)}.",
                       f"Page took {lt / 1000:.2f} s to load, more than {secs:g} s."))
    if any(k in exp for k in ("visible", "horizontal scroll", "fits", "collapses", "cut off")):
        cut = obs.get("offscreen_elements") or []
        over = obs.get("horizontal_overflow")
        ok = not cut and not over
        w = obs.get("viewport_width")
        checks.append((ok, f"Everything fits at {w} px, no horizontal scroll.",
                       f"At {w} px the page is {obs.get('page_width')} px wide"
                       + (f" and these are cut off: {', '.join(cut[:3])}." if cut else ", so it scrolls sideways.")))
    if "broken" in exp or "link" in exp:
        broken = obs.get("broken_links") or []
        checks.append((not broken, f"All {obs.get('links_checked', 0)} links work.",
                       f"{len(broken)} broken link(s): {', '.join(broken[:3])}."))
    if "https" in exp:
        checks.append((obs.get("https"), "The site uses HTTPS.", "The site does not use HTTPS."))

    if not checks:  # generic: page loaded fine and nothing crashed
        st = obs.get("last_status") or 200
        ok = st < 400 and not obs.get("error_leaks")
        checks.append((ok, "Steps completed and the page responded normally.",
                       f"The page returned status {st}" + (" and showed error details." if obs.get("error_leaks") else ".")))

    fails = [c for c in checks if not c[0]]
    if fails:
        return {"status": "Fail", "reason": fails[0][2]}
    return {"status": "Pass", "reason": " ".join(c[1] for c in checks[:2])}


def judge_case(case, obs: dict, screenshot_jpeg: bytes | None) -> dict:
    hint = rule_judge(case, obs)
    if ai.enabled():
        o = {k: v for k, v in obs.items() if v not in (None, [], "")}
        content = [{"type": "text", "text":
                    f"Test case {case.case_id}: {case.scenario}\nSteps: {case.steps}\n"
                    f"EXPECTED RESULT: {case.expected}\nType: {case.type}\n\n"
                    f"Robot observations: {json.dumps(o, ensure_ascii=False)[:6000]}\n\n"
                    f"Automatic keyword check (may be wrong): {hint['status']} - {hint['reason']}"}]
        if screenshot_jpeg:
            content.append(ai.image_block(screenshot_jpeg))
        data = ai.ask_json(JUDGE_SYSTEM, content, max_tokens=400)
        if isinstance(data, dict) and data.get("status") in ("Pass", "Fail", "Error"):
            return {"status": data["status"], "reason": str(data.get("reason") or "")[:500], "by": "claude"}
    hint["by"] = "rules"
    return hint


def judge_load(case, m: dict) -> dict:
    exp = (case.expected or "").lower()
    avg_limit = _num(r"(?:average|avg|respon\w*)[^.%]*?under\s+(\d+(?:\.\d+)?)\s*(?:s|sec|seconds?)\b", exp)
    if avg_limit is None:
        avg_limit = _num(r"under\s+(\d+(?:\.\d+)?)\s*(?:s|sec|seconds?)\b", exp) or 3.0
    err_limit = _num(r"errors?[^%]*?under\s+(\d+(?:\.\d+)?)\s*%", exp)
    err_limit = 1.0 if err_limit is None else err_limit
    p95_limit = _num(r"95\w*[^.]*?under\s+(\d+(?:\.\d+)?)\s*s", exp) or 5.0
    facts = (f"{m['users']} users for {m['duration_s']} s: {m['total']} requests, average "
             f"{fmt_ms(m['avg_ms'])}, 95th percentile {fmt_ms(m['p95_ms'])}, {m['error_rate']:.1f}% errors.")
    if m["total"] == 0:
        return {"status": "Error", "reason": "No requests completed. Is the site reachable?", "by": "rules"}
    problems = []
    if m["avg_ms"] >= avg_limit * 1000:
        problems.append(f"average response {m['avg_ms'] / 1000:.2f} s is over {avg_limit:g} s")
    if m["p95_ms"] >= p95_limit * 1000:
        problems.append(f"95th percentile {m['p95_ms'] / 1000:.2f} s is over {p95_limit:g} s")
    if m["error_rate"] >= err_limit:
        problems.append(f"error rate {m['error_rate']:.1f}% is over {err_limit:g}%")
    if problems:
        return {"status": "Fail", "reason": f"Under load the {'; '.join(problems)}. " + facts, "by": "rules"}
    return {"status": "Pass", "reason": facts, "by": "rules"}
