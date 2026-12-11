"""AI step interpreter: turns plain-English test steps into browser actions.

Claude does the work when ANTHROPIC_API_KEY is set. Without a key (or if the API
fails) a rule-based interpreter handles the common SQA patterns: login, wrong
password, lockout, empty form, SQL injection, script text, URL tampering, page load
time, screen width and footer links.
"""
import json
import re

from . import ai

WRONG_PASSWORD = "WrongPass!234"
SQLI_PAYLOAD = "' OR 1=1 --"
XSS_PAYLOAD = "<script>alert('xss')</script>"

ACTION_SCHEMA = """Allowed actions (each one a JSON object):
- {"action":"goto","url":"<absolute URL or path relative to the base URL>"}
- {"action":"click","selector":"<css>","target":"<visible text or label>"}
- {"action":"fill","selector":"<css>","target":"<label>","value":"<text>"}
- {"action":"press","selector":"<css, optional>","key":"Enter"}
- {"action":"select","selector":"<css>","value":"<option label or value>"}
- {"action":"check","selector":"<css>"}
- {"action":"wait","ms":1000}
- {"action":"set_viewport","width":360,"height":800}
- {"action":"measure_load"}   reloads the current page and records its load time
- {"action":"check_links","scope":"footer"}   requests every link inside the CSS scope, records broken ones
- {"action":"tamper_url"}   changes the numeric id in the current URL (or in a link on the page) and opens it
- {"action":"repeat","times":5,"actions":[ ... ]}
Every action may also have "description": a short present-tense phrase shown to the tester,
for example "typing the email" or "clicking \\"Sign in\\"".
Special targets you may use instead of a selector: "@email", "@password", "@submit", "@text"
(first text box), "@search", and "@link:<regex>" (a link whose text matches)."""

CHECK_SCHEMA = """Checks run after the actions, on the final page, and decide Pass/Fail without you.
Allowed checks (each one a JSON object, all must pass):
- {"check":"url_contains","value":"/inventory"}            {"check":"url_not_contains","value":"..."}
- {"check":"text_visible","text":"exact words the page should show"}   (case-insensitive)
- {"check":"text_absent","text":"..."}
- {"check":"element_visible","selector":"<css>"}            {"check":"element_absent","selector":"<css>"}
- {"check":"element_text","selector":"<css>","text":"..."}  (element's text contains it)
- {"check":"element_count","selector":"<css>","min":1,"max":10}
- {"check":"sorted","selector":"<css of each value>","order":"asc|desc","numeric":true}
- {"check":"status_in","values":[401,403,404]}             (HTTP status of the last page load)
- {"check":"load_time_under","ms":3000}                     (needs a measure_load action)
- {"check":"fits_screen"}          no horizontal scroll and no menu/button cut off
- {"check":"no_script_ran"}        no JavaScript alert/dialog appeared
- {"check":"no_error_details"}     no SQL errors or stack traces on the page
- {"check":"no_broken_links"}      (needs a check_links action)
Every check may have "description": a short phrase such as "error message shown".
Write checks for exactly what the EXPECTED RESULT says, using selectors and texts from the page
where you can. Do not invent exact wording you have not seen; prefer a short distinctive part."""

PLAN_SYSTEM = f"""You are the step interpreter of AI Test Runner, a QA robot.
Convert one manual test case into browser actions that Playwright will execute,
plus checks that verify the expected result.
The browser is already open on the "current page" described below.

{ACTION_SCHEMA}

{CHECK_SCHEMA}

Rules:
- Prefer selectors copied exactly from the element list. If the element is on another page,
  first click the link that opens it, or goto its path.
- For the site's valid test account use the placeholders {{{{valid_email}}}} and {{{{valid_password}}}}.
  Never invent real credentials. For a wrong password use "{WRONG_PASSWORD}".
- Put attack strings in literally, e.g. {SQLI_PAYLOAD} or {XSS_PAYLOAD}.
- Do not add checks or assertions: a separate step judges the result against the expected result.
- End with the action that leads to the state the expected result describes.
- Name test users exactly as the steps do (e.g. "standard_user"); use the placeholders only for
  "valid / correct" credentials with no user named.
Reply with JSON only: {{"actions":[...],"checks":[...]}}"""

REPAIR_SYSTEM = f"""You are the step interpreter of AI Test Runner, a QA robot.
An action failed while running a test case. Look at the current page and return the actions
still needed to finish the test case (replace the failed action with one that works).

{ACTION_SCHEMA}

Use {{{{valid_email}}}} / {{{{valid_password}}}} for the valid test account.
Reply with JSON only: {{"actions":[...]}}  (an empty list if the test case is already finished)."""

LOAD_RE = re.compile(r"(\d+)\s*(?:virtual\s+|concurrent\s+|simultaneous\s+)?users", re.I)


# ---------------------------------------------------------------- load cases
def is_load_case(case) -> bool:
    text = f"{case.scenario} {case.steps}"
    if LOAD_RE.search(text):
        return True
    return case.type == "Performance" and re.search(r"\b(load|stress|spike)\s+test", text, re.I) is not None


def parse_load(case, default_users: int = 100) -> dict:
    text = f"{case.scenario}. {case.steps}"
    m = LOAD_RE.search(text)
    users = int(m.group(1)) if m else default_users
    duration = 60
    d = re.search(r"(\d+)\s*(seconds?|secs?|s|minutes?|mins?|m)\b", case.steps, re.I)
    if d:
        n = int(d.group(1))
        duration = n * 60 if d.group(2).lower().startswith("m") else n
    path = ""
    p = re.search(r"\bto (?:the )?([\w\- /]+?) page", case.steps, re.I)
    if p:
        word = p.group(1).strip().lower()
        if word not in ("home", "main", "landing", "index", "start"):
            path = "/" + re.sub(r"\s+", "-", word)
    kind = "spike" if "spike" in text.lower() else "stress" if "stress" in text.lower() else "load"
    return {"users": users, "duration_s": duration, "path": path, "kind": kind}


# ---------------------------------------------------------------- browser cases
def _snapshot_text(snapshot: dict) -> str:
    return (f"Current page: {snapshot.get('url')} | title: {snapshot.get('title')}\n"
            f"Interactive elements: {json.dumps(snapshot.get('elements', [])[:70], ensure_ascii=False)}\n"
            f"Visible text (start): {snapshot.get('text', '')[:1200]}")


def _case_text(case) -> str:
    return (f"Test case {case.case_id}: {case.scenario}\nSteps: {case.steps}\n"
            f"Expected result: {case.expected}\nType: {case.type}")


def _valid_actions(data) -> list | None:
    if not isinstance(data, dict) or not isinstance(data.get("actions"), list):
        return None
    return [a for a in data["actions"] if isinstance(a, dict) and a.get("action")]


def plan_hash(case, base_url: str) -> str:
    import hashlib
    raw = "|".join([PLAN_VERSION, base_url, case.scenario or "", case.steps or "", case.expected or ""])
    return hashlib.sha1(raw.encode()).hexdigest()


PLAN_VERSION = "2"


def plan_case(case, snapshot: dict, base_url: str) -> dict:
    """Return {"actions": [...], "checks": [...], "source": "ai"|"rules"}."""
    if ai.enabled():
        content = f"Base URL: {base_url}\n{_snapshot_text(snapshot)}\n\n{_case_text(case)}"
        data = ai.ask_json(PLAN_SYSTEM, content, max_tokens=2500)
        actions = _valid_actions(data)
        if actions:
            checks = [c for c in (data.get("checks") or []) if isinstance(c, dict) and c.get("check")]
            return {"actions": actions, "checks": checks, "source": "ai", "model": ai.provider()}
    return {"actions": rule_plan(case, snapshot), "checks": [], "source": "rules"}


def repair_plan(case, done: list, failed: dict, error: str, snapshot: dict, base_url: str) -> list | None:
    if not ai.enabled():
        return None
    content = (f"Base URL: {base_url}\n{_case_text(case)}\n\nActions already done: {json.dumps(done)}\n"
               f"Failed action: {json.dumps(failed)}\nError: {error}\n\n{_snapshot_text(snapshot)}")
    return _valid_actions(ai.ask_json(REPAIR_SYSTEM, content))


def rule_plan(case, snapshot: dict) -> list:
    """Rule-based fallback interpreter."""
    s = f"{case.scenario} {case.steps}".lower()
    acts: list[dict] = []
    has_password_field = any(e.get("type") == "password" for e in snapshot.get("elements", []))

    def open_login():
        if not has_password_field:
            acts.append({"action": "click", "target": "@link:log ?in|sign ?in|login|account",
                         "description": "opening the login page"})

    def login(password: str):
        acts.extend([
            {"action": "fill", "target": "@email", "value": "{{valid_email}}", "description": "typing the email"},
            {"action": "fill", "target": "@password", "value": password, "description": "typing the password"},
            {"action": "click", "target": "@submit", "description": "clicking \"Sign in\""},
        ])

    loginish = any(k in s for k in ("login", "log in", "sign in", "signin", "password", "email", "credential"))
    width = re.search(r"(\d{3,4})\s*(?:px|pixels?)\b", s)
    times = re.search(r"(\d+)\s*times", s)
    wrong = any(k in s for k in ("wrong", "invalid", "incorrect", "bad password"))

    if width or any(k in s for k in ("mobile view", "tablet view", "responsive")):
        w = int(width.group(1)) if width else (820 if "tablet" in s else 360)
        acts += [{"action": "set_viewport", "width": w, "height": 800, "description": f"resizing to {w} px"},
                 {"action": "goto", "url": "", "description": "opening the page"},
                 {"action": "wait", "ms": 500}]
    elif "load time" in s or ("measure" in s and "load" in s):
        acts += [{"action": "goto", "url": "", "description": "opening the home page"},
                 {"action": "measure_load", "description": "measuring load time"}]
    elif "link" in s and any(k in s for k in ("footer", "every link", "all link", "broken")):
        scope = "footer" if "footer" in s else "body"
        acts.append({"action": "check_links", "scope": scope, "description": f"checking every link in the {scope}"})
    elif "url" in s and any(k in s for k in (" id", "tamper", "private", "another user")):
        open_login()
        login("{{valid_password}}")
        acts.append({"action": "tamper_url", "description": "changing the ID in the URL"})
    elif "sql" in s or re.search(r"or\s+1\s*=\s*1", s):
        if loginish:
            open_login()
            acts += [{"action": "fill", "target": "@email", "value": SQLI_PAYLOAD, "description": "typing SQL injection text"},
                     {"action": "fill", "target": "@password", "value": SQLI_PAYLOAD, "description": "typing the password"},
                     {"action": "click", "target": "@submit", "description": "clicking \"Sign in\""}]
        else:
            acts += [{"action": "fill", "target": "@text", "value": SQLI_PAYLOAD, "description": "typing SQL injection text"},
                     {"action": "press", "target": "@text", "key": "Enter", "description": "submitting"}]
    elif "script" in s or "xss" in s:
        acts += [{"action": "fill", "target": "@text", "value": XSS_PAYLOAD, "description": "typing a script tag"},
                 {"action": "press", "target": "@text", "key": "Enter", "description": "submitting"},
                 {"action": "wait", "ms": 800}]
    elif any(k in s for k in ("empty", "leave all", "blank", "without filling")):
        if loginish or "form" in s:
            open_login()
        acts.append({"action": "click", "target": "@submit", "description": "clicking Submit with empty fields"})
    elif loginish:
        open_login()
        if wrong and times:
            n = min(int(times.group(1)), 20)
            acts.append({"action": "repeat", "times": n, "description": f"trying a wrong password {n} times",
                         "actions": [
                             {"action": "fill", "target": "@email", "value": "{{valid_email}}"},
                             {"action": "fill", "target": "@password", "value": WRONG_PASSWORD},
                             {"action": "click", "target": "@submit"}]})
        else:
            login(WRONG_PASSWORD if wrong else "{{valid_password}}")
    else:
        acts += [{"action": "goto", "url": "", "description": "opening the site"},
                 {"action": "wait", "ms": 500}]
    return acts
