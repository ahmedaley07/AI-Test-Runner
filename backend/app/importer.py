"""Excel / CSV test case import with automatic column mapping."""
import csv
import io
import re

from openpyxl import Workbook, load_workbook

FIELDS = ["case_id", "scenario", "steps", "expected", "type", "priority"]

# header aliases (normalised: lower case, letters/digits only)
ALIASES = {
    "case_id": ["id", "testid", "tcid", "testcaseid", "caseid", "tc", "no", "sno", "testno"],
    "scenario": ["scenario", "title", "name", "testcase", "testcasename", "summary", "testscenario", "description"],
    "steps": ["steps", "teststeps", "procedure", "actions", "stepstoreproduce", "teststep"],
    "expected": ["expected", "expectedresult", "expectedresults", "expectedoutcome", "expectedbehaviour",
                 "expectedbehavior", "result"],
    "type": ["type", "testtype", "category", "kind"],
    "priority": ["priority", "severity", "importance", "prio"],
}

TYPE_MAP = {
    "functional": "Functional", "function": "Functional",
    "security": "Security", "sec": "Security",
    "performance": "Performance", "load": "Performance", "stress": "Performance", "spike": "Performance",
    "ui": "UI", "uiresponsive": "UI", "responsive": "UI", "usability": "UI", "layout": "UI",
    "compatibility": "Compatibility", "crossbrowser": "Compatibility",
    "regression": "Regression",
}
PRIORITY_MAP = {"high": "High", "critical": "High", "p1": "High", "1": "High", "major": "High",
                "medium": "Medium", "med": "Medium", "normal": "Medium", "p2": "Medium", "2": "Medium",
                "low": "Low", "minor": "Low", "p3": "Low", "3": "Low", "trivial": "Low"}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def normalize_type(value: str) -> str:
    return TYPE_MAP.get(_norm(value), "Functional" if not str(value or "").strip() else str(value).strip().title())


def normalize_priority(value: str) -> str:
    return PRIORITY_MAP.get(_norm(value), "Medium")


def parse_file(filename: str, data: bytes) -> tuple[list[str], list[dict]]:
    """Return (headers, rows) from an .xlsx or .csv upload."""
    name = filename.lower()
    if name.endswith((".xlsx", ".xlsm")):
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        ws = wb.worksheets[0]
        rows_iter = ws.iter_rows(values_only=True)
        raw = [list(r) for r in rows_iter]
    elif name.endswith((".csv", ".txt")):
        text = data.decode("utf-8-sig", errors="replace")
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        raw = [r for r in csv.reader(io.StringIO(text), dialect)]
    else:
        raise ValueError("Upload an .xlsx or .csv file")

    raw = [r for r in raw if any(str(c or "").strip() for c in r)]
    if not raw:
        raise ValueError("The file is empty")

    # header = first row that has at least two non-empty cells
    h_idx = next((i for i, r in enumerate(raw[:10]) if sum(bool(str(c or "").strip()) for c in r) >= 2), 0)
    headers = []
    for i, h in enumerate(raw[h_idx]):
        h = str(h).strip() if h is not None else ""
        h = h or f"Column {i + 1}"
        while h in headers:
            h += " (2)"
        headers.append(h)
    rows = []
    for r in raw[h_idx + 1:]:
        row = {headers[i]: ("" if v is None else str(v).strip()) for i, v in enumerate(r) if i < len(headers)}
        if any(row.values()):
            rows.append(row)
    return headers, rows


def guess_mapping(headers: list[str]) -> dict[str, str | None]:
    mapping: dict[str, str | None] = {}
    used = set()
    for field in FIELDS:
        found = None
        for h in headers:
            if h in used:
                continue
            if _norm(h) in ALIASES[field]:
                found = h
                break
        if not found:  # partial match, e.g. "Expected Result (if any)"
            for h in headers:
                n = _norm(h)
                if h not in used and any(a in n for a in ALIASES[field] if len(a) > 3):
                    found = h
                    break
        mapping[field] = found
        if found:
            used.add(found)
    return mapping


def apply_mapping(rows: list[dict], mapping: dict[str, str | None], start_index: int = 1) -> list[dict]:
    out = []
    for i, row in enumerate(rows):
        get = lambda f: (row.get(mapping.get(f) or "", "") or "").strip()  # noqa: E731
        item = {
            "case_id": get("case_id") or f"TC-{start_index + i:02d}",
            "scenario": get("scenario"),
            "steps": get("steps"),
            "expected": get("expected"),
            "type": normalize_type(get("type")),
            "priority": normalize_priority(get("priority")),
        }
        if item["scenario"] or item["steps"]:
            out.append(item)
    return out


SAMPLE_CASES = [
    ("TC-01", "Valid login", "Enter correct email and password, click Login", "Dashboard opens", "Functional", "High"),
    ("TC-02", "Invalid login", "Enter a wrong password, click Login", "Error message shown, no login", "Functional", "High"),
    ("TC-03", "Empty form", "Leave all fields empty, click Submit", "Required-field messages shown", "Functional", "Medium"),
    ("TC-04", "Login lock", "Enter a wrong password 5 times", "Account locked message", "Security", "High"),
    ("TC-05", "SQL injection", "Type ' OR 1=1 -- in the login field", "Login fails, no error details shown", "Security", "High"),
    ("TC-06", "Script text", "Type a script tag in a text field and submit", "Text is cleaned, no script runs", "Security", "High"),
    ("TC-07", "URL tampering", "Change the ID in a private page URL", "Access denied (403) or redirect", "Security", "High"),
    ("TC-08", "Page load time", "Open the home page and measure load time", "Loads in under 3 seconds", "Performance", "Medium"),
    ("TC-09", "Load 100 users", "Send 100 users to the login page for 2 minutes", "Average response under 3 s, errors under 1%", "Performance", "High"),
    ("TC-10", "Mobile view", "Open the site at 360 px width", "Menu and buttons fully visible", "UI", "Medium"),
]
HEADERS = ["ID", "Scenario", "Steps", "Expected result", "Type", "Priority"]


def template_xlsx() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Test cases"
    ws.append(HEADERS)
    for row in SAMPLE_CASES:
        ws.append(list(row))
    for col, width in zip("ABCDEF", (8, 22, 48, 40, 14, 10)):
        ws.column_dimensions[col].width = width
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def template_csv() -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(HEADERS)
    w.writerows(SAMPLE_CASES)
    return buf.getvalue().encode()
