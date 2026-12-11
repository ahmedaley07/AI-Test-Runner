"""API tests with FastAPI's TestClient on a temporary SQLite database."""
import os
import tempfile

os.environ["DATA_DIR"] = tempfile.mkdtemp()
os.environ["ANTHROPIC_API_KEY"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from app import importer  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)


def auth():
    r = client.post("/api/auth/register", json={"name": "Tester", "email": "t@example.com", "password": "secret123"})
    if r.status_code == 400:
        r = client.post("/api/auth/login", json={"email": "t@example.com", "password": "secret123"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_requires_login():
    with TestClient(app) as c:
        assert c.get("/api/projects").status_code == 401


def test_project_cases_import_flow():
    with TestClient(app):
        h = auth()
        p = client.post("/api/projects", json={"name": "Shop", "url": "https://shop.example.com/",
                                               "test_email": "a@b.c", "test_password": "x"}, headers=h).json()
        assert p["url"] == "https://shop.example.com" and p["has_test_password"] and "test_password" not in p

        c = client.post(f"/api/projects/{p['id']}/cases", json={"scenario": "Valid login", "type": "load"},
                        headers=h).json()
        assert c["case_id"] == "TC-01" and c["type"] == "Performance"
        c2 = client.patch(f"/api/cases/{c['id']}", json={"priority": "p1"}, headers=h).json()
        assert c2["priority"] == "High"

        prev = client.post(f"/api/projects/{p['id']}/import/preview", headers=h,
                           files={"file": ("cases.xlsx", importer.template_xlsx())}).json()
        assert prev["row_count"] == 10 and prev["mapping"]["steps"] == "Steps"
        created = client.post(f"/api/projects/{p['id']}/import/commit", headers=h,
                              json={"token": prev["token"], "mapping": prev["mapping"], "replace": True}).json()
        assert len(created) == 10
        cases = client.get(f"/api/projects/{p['id']}/cases", headers=h).json()
        assert [x["case_id"] for x in cases][:2] == ["TC-01", "TC-02"]

        prev = client.post(f"/api/projects/{p['id']}/runs/preview", headers=h,
                           json={"types": ["Functional", "UI", "Security", "Performance"],
                                 "browsers": ["chrome", "firefox"], "sizes": ["desktop", "mobile"]}).json()
        assert prev["load_jobs"] == 1 and prev["browser_jobs"] == 9 * 4


def test_bad_upload():
    with TestClient(app):
        h = auth()
        p = client.post("/api/projects", json={"name": "X", "url": "https://x.example.com"}, headers=h).json()
        r = client.post(f"/api/projects/{p['id']}/import/preview", headers=h,
                        files={"file": ("notes.pdf", b"%PDF-1.4")})
        assert r.status_code == 400


def test_practice_site_security_rules():
    with TestClient(app):
        c = TestClient(app)
        c.get("/practice/__reset")
        r = c.post("/practice/login", data={"email": "", "password": ""})
        assert "Email is required" in r.text
        for _ in range(5):
            r = c.post("/practice/login", data={"email": "demo@practice.test", "password": "nope"})
        assert "locked" in r.text
        c.get("/practice/__reset")
        r = c.post("/practice/login", data={"email": "demo@practice.test", "password": "Demo@123"})
        assert "Dashboard" in r.text
        assert c.get("/practice/account?id=2").status_code == 403
        assert "&lt;script&gt;" in c.get("/practice/search", params={"q": "<script>x</script>"}).text
