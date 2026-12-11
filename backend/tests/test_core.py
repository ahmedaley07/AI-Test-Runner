"""Unit tests for the parts that don't need a browser: import, interpreter rules, judge, metrics."""
from types import SimpleNamespace as NS

from app import importer
from app.engine.interpreter import is_load_case, parse_load, rule_plan
from app.engine.judge import judge_load, rule_judge
from app.engine.metrics import compare_runs, compute_metrics


def case(**kw):
    base = dict(case_id="TC-01", scenario="", steps="", expected="", type="Functional", priority="High", id=1)
    base.update(kw)
    return NS(**base)


def result(case_id, status, priority="High", details=None):
    return NS(case_id=case_id, scenario=case_id, status=status, priority=priority, details=details or {},
              duration_ms=100)


# ---------- import
def test_csv_import_and_mapping():
    headers, rows = importer.parse_file("cases.csv", importer.template_csv())
    assert headers == importer.HEADERS and len(rows) == 10
    mapping = importer.guess_mapping(headers)
    assert mapping == {"case_id": "ID", "scenario": "Scenario", "steps": "Steps",
                       "expected": "Expected result", "type": "Type", "priority": "Priority"}
    items = importer.apply_mapping(rows, mapping)
    assert items[3]["case_id"] == "TC-04" and items[3]["type"] == "Security"


def test_xlsx_import():
    headers, rows = importer.parse_file("cases.xlsx", importer.template_xlsx())
    assert len(rows) == 10 and rows[0]["Scenario"] == "Valid login"


def test_mapping_aliases_and_normalisation():
    m = importer.guess_mapping(["Test Case ID", "Title", "Test Steps", "Expected Outcome", "Category", "Severity"])
    assert None not in m.values()
    assert importer.normalize_type("load") == "Performance"
    assert importer.normalize_type("Responsive") == "UI"
    assert importer.normalize_priority("P1") == "High"


def test_semicolon_csv_and_missing_ids():
    data = "Scenario;Steps;Expected\nLogin;Enter email;Dashboard\nLogout;Click logout;Login page\n".encode()
    headers, rows = importer.parse_file("x.csv", data)
    items = importer.apply_mapping(rows, importer.guess_mapping(headers), start_index=5)
    assert [i["case_id"] for i in items] == ["TC-05", "TC-06"]


# ---------- interpreter (rule-based fallback)
SNAP_HOME = {"elements": [{"type": "search"}], "text": ""}


def test_load_detection_and_parsing():
    c = case(scenario="Load 100 users", steps="Send 100 users to the login page for 2 minutes", type="Performance")
    assert is_load_case(c)
    assert parse_load(c) == {"users": 100, "duration_s": 120, "path": "/login", "kind": "load"}
    assert not is_load_case(case(steps="Open the home page and measure load time", type="Performance"))


def test_rule_plan_lockout_repeats():
    plan = rule_plan(case(steps="Enter a wrong password 5 times"), SNAP_HOME)
    assert plan[0]["target"].startswith("@link:")
    assert plan[-1]["action"] == "repeat" and plan[-1]["times"] == 5


def test_rule_plan_viewport_and_sqli():
    assert rule_plan(case(steps="Open the site at 360 px width"), SNAP_HOME)[0] == \
        {"action": "set_viewport", "width": 360, "height": 800, "description": "resizing to 360 px"}
    sqli = rule_plan(case(steps="Type ' OR 1=1 -- in the login field"), SNAP_HOME)
    assert any(a.get("value") == "' OR 1=1 --" for a in sqli)


# ---------- judge
def test_rule_judge_login_and_required():
    ok = rule_judge(case(expected="Dashboard opens"), {"final_url": "http://x/dashboard", "page_text": ""})
    assert ok["status"] == "Pass"
    bad = rule_judge(case(expected="Required-field messages shown"), {"page_text": "Sign in", "final_url": "x"})
    assert bad["status"] == "Fail"


def test_rule_judge_xss_and_layout():
    xss = rule_judge(case(expected="Text is cleaned, no script runs"), {"dialogs": ["alert: xss"], "page_text": ""})
    assert xss["status"] == "Fail"
    layout = rule_judge(case(expected="Menu and buttons fully visible"),
                        {"horizontal_overflow": True, "offscreen_elements": ["Menu"], "viewport_width": 360,
                         "page_width": 640, "page_text": ""})
    assert layout["status"] == "Fail" and "360" in layout["reason"]


def test_judge_load_thresholds():
    m = {"users": 100, "duration_s": 60, "total": 1000, "failed": 30, "error_rate": 3.0, "avg_ms": 800, "p95_ms": 1500}
    c = case(expected="Average response under 3 s, errors under 1%")
    assert judge_load(c, m)["status"] == "Fail"
    m.update(failed=2, error_rate=0.2)
    assert judge_load(c, m)["status"] == "Pass"


# ---------- metrics
def test_metrics_and_verdict():
    rs = [result(f"TC-{i}", "Pass") for i in range(19)] + [result("TC-X", "Fail", "Medium")]
    m = compute_metrics(rs)
    assert m["pass_rate"] == 95.0 and m["verdict"] == "Go"
    m2 = compute_metrics(rs + [result("TC-Y", "Fail", "High")])
    assert m2["verdict"] == "No-Go" and m2["failed_by_severity"]["High"] == 1


def test_compare_runs():
    old = [result("TC-01", "Pass"), result("TC-02", "Fail"), result("TC-03", "Pass")]
    new = [result("TC-01", "Pass"), result("TC-02", "Pass"), result("TC-03", "Fail")]
    d = compare_runs(old, new)
    assert [x["case_id"] for x in d["fixed"]] == ["TC-02"]
    assert [x["case_id"] for x in d["broke"]] == ["TC-03"]
    assert len(d["same"]) == 1


# ---------- Claude path (API mocked, no network)
def test_plan_uses_claude_when_enabled(monkeypatch):
    from app.engine import ai, interpreter, judge
    monkeypatch.setattr(ai, "enabled", lambda: True)
    monkeypatch.setattr(ai, "ask_json", lambda system, content, max_tokens=1500: {
        "actions": [{"action": "click", "selector": "#login", "description": "opening login"}, {"bad": 1}],
        "checks": [{"check": "url_contains", "value": "/inventory"}, "junk"]})
    plan = interpreter.plan_case(case(steps="Log in"), SNAP_HOME, "http://x")
    assert plan["source"] == "ai" and plan["actions"] == [
        {"action": "click", "selector": "#login", "description": "opening login"}]
    assert plan["checks"] == [{"check": "url_contains", "value": "/inventory"}]

    monkeypatch.setattr(ai, "ask_json", lambda *a, **k: {"status": "Fail", "reason": "No error shown."})
    v = judge.judge_case(case(expected="Error message shown"), {"page_text": ""}, b"jpeg")
    assert v == {"status": "Fail", "reason": "No error shown.", "by": "claude"}


def test_claude_failure_falls_back_to_rules(monkeypatch):
    from app.engine import ai, interpreter
    monkeypatch.setattr(ai, "enabled", lambda: True)
    monkeypatch.setattr(ai, "ask_json", lambda *a, **k: None)
    assert interpreter.plan_case(case(steps="Open the site at 360 px width"), SNAP_HOME, "http://x")["source"] == "rules"


def test_extract_json():
    from app.engine.ai import extract_json
    assert extract_json('Sure!\n```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('{"status": "Pass"} trailing') == {"status": "Pass"}
    assert extract_json("no json") is None


def test_extract_json_with_reasoning_text():
    from app.engine.ai import extract_json
    reply = "<think>maybe {x}</think> Here: {not json} then {\"actions\": [{\"action\": \"goto\"}]}"
    assert extract_json(reply) == {"actions": [{"action": "goto"}]}


def test_verdict_from_checks():
    from app.engine.runner import verdict_from_checks
    ok = verdict_from_checks([{"description": "error shown", "ok": True, "detail": ""}], {})
    assert ok["status"] == "Pass"
    bad = verdict_from_checks([{"description": "error shown", "ok": False, "detail": '"Sorry" is not on the page'}], {})
    assert bad["status"] == "Fail" and "Sorry" in bad["reason"]


def test_ai_falls_back_to_groq_when_openrouter_quota_is_used(monkeypatch):
    from app.engine import ai
    monkeypatch.setattr(ai, "ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(ai, "OPENROUTER_API_KEY", "or-key")
    monkeypatch.setattr(ai, "GROQ_API_KEY", "groq-key")
    ai._cooldown.clear()
    calls = []

    def fake(name, url, key, models, system, content, max_tokens, vision):
        calls.append(name)
        return (None, True) if name == "OpenRouter" else ('{"ok": 1}', False)
    monkeypatch.setattr(ai, "_openai_compatible", fake)
    assert ai.ask_json("s", "hi") == {"ok": 1}
    assert ai.ask_json("s", "hi") == {"ok": 1}
    assert calls == ["OpenRouter", "Groq", "Groq"]   # OpenRouter skipped while on cooldown
    ai._cooldown.clear()
