# AI Test Runner

A web tool that runs software test cases on a website by itself and reports which ones passed or failed.
A tester writes test cases in a table (or imports them from Excel/CSV), gives the website URL, and a
robot opens a real browser, carries out every step, and returns a Pass/Fail report with screenshots,
reasons, quality metrics and a Go / No-Go release verdict.

**Live:** https://ai-test-runner-kappa.vercel.app (demo login: `demo@airunner.dev` / `demo1234`; tests need the worker, see *Live deployment*)

> SQA project by **Ahmed Ali**: test design, execution, defect reporting and quality metrics, done by the tool instead of by hand.

| Test Cases | Live Run |
|---|---|
| ![Test cases](docs/screenshots/test-cases.png) | ![Live run](docs/screenshots/live-run.png) |
| **Report** | **History & regression compare** |
| ![Report](docs/screenshots/report.png) | ![History](docs/screenshots/history.png) |

## How it works

```
Test cases (table / Excel / CSV) + website URL
        │
        ▼
 FastAPI backend ── run queue ──► Claude step interpreter   "enter a wrong password 5 times"
        │                               │  → JSON browser actions
        │                               ▼
        │                         Playwright browser robot (Chrome, Firefox, Safari/WebKit, Edge)
        │                               │  clicks, types, screenshots, observations
        │                               ▼
        │                         Claude judge: expected vs what happened → Pass / Fail + reason
        │
        ├──► Load engine (async HTTP, 50–500 virtual users, no browser)
        ▼
 SQLite / PostgreSQL ──► Report: status, reason, screenshot, timing, metrics, AI summary, PDF
```

**Without an API key** the app still works: a built-in rule-based interpreter and judge handle the
common SQA cases (login, wrong password, lockout, empty form, SQL injection, script text, URL tampering,
page load time, screen width, footer links, load tests). With `ANTHROPIC_API_KEY` set, Claude reads
any plain-English step, repairs a step that fails (e.g. a button with a different name), looks at the
final screenshot to decide Pass/Fail, and writes the report summary.

## Features

| Feature | What it does |
|---|---|
| Test case table | Add, edit (click any cell), delete; columns ID, scenario, steps, expected result, type, priority; filter by type |
| Excel/CSV import | Upload `.xlsx` or `.csv`, columns are matched automatically, fix the mapping, preview, import |
| AI step interpreter | Claude turns plain-English steps into browser actions (rule-based fallback offline) |
| Auto browser runner | Playwright on Chrome, Firefox, Safari (WebKit) and Edge, at Desktop 1440, Tablet 820 and Mobile 390 |
| Load engine | 50, 100, 250 or 500 virtual users with plain HTTP; average, 95th percentile, error rate, live graph |
| Live Run | Live browser view with the robot's current step highlighted, running Pass/Fail count, Stop button |
| Pass/Fail report | Status, reason, screenshot and time per test; tester can override a wrong result |
| Summary metrics | Pass rate, failures by severity, average / 95th percentile response, error rate, Go / No-Go verdict |
| AI summary + PDF | Plain-language summary of what failed and why; one-click PDF export |
| Run history & regression | Every run is saved; **Re-run** repeats the suite; **Compare** shows Fixed / Broke / Same |

Test types: Functional, Security (basic), Performance (page load + load), UI / Responsive, Compatibility, Regression.

## Quick start

Requirements: **Python 3.10+** and **Node.js 18+**.

### 1. Backend

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium firefox webkit   # browsers for the robot
cp .env.example .env                                   # Windows: copy .env.example .env
# optional: put your ANTHROPIC_API_KEY in .env
python -m app.seed                                     # demo account + Practice Store project
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173** and sign in with **demo@airunner.dev / demo1234**.

**One-server mode:** run `npm run build` in `frontend/`, then the backend serves the app itself at
http://localhost:8000 (handy for the demo laptop).

## Live deployment (Vercel + Neon + laptop worker)

The website and API run on **Vercel**, data lives in **Neon Postgres**, and the browser robot runs
in a small **worker** on your laptop, because Vercel's serverless functions cannot run a browser:

```
 Browser ──► Vercel: React app + FastAPI (/api, /files, /practice) ──► Neon Postgres
                                                                          ▲
                        your laptop: python -m app.worker ── Playwright ──┘  (picks queued runs,
                                                                             writes live frames,
                                                                             screenshots, results)
```

**Run tests on the live site**

1. Set up the backend once (see Quick start, step 1: venv, `pip install -r requirements.txt`, `playwright install`).
2. In `backend/.env` put the **same** database the site uses:
   ```
   DATABASE_URL=postgresql://...   # Neon console → project ai-test-runner → Connect (or Vercel → Settings → Environment Variables)
   ANTHROPIC_API_KEY=...           # optional, lets Claude read the steps
   ```
3. Start the worker and leave it running:
   ```bash
   cd backend
   python -m app.worker
   ```
4. Open the live site → Run Settings shows **Test worker: Online** → **Start Run**.
   If the worker is off, the run waits in the queue and starts as soon as the worker comes online.

**Deploy your own copy**

1. Create a Postgres database (Neon free plan works).
2. Import this repo in Vercel (`vercel.json` already sets the build, the Python function in
   `api/index.py`, and the routes).
3. Add environment variables: `DATABASE_URL`, `SECRET_KEY` (long random string), `RUN_MODE=worker`.
4. Deploy, then create the demo data against the same database:
   `DATABASE_URL=... python -m app.seed --base https://your-app.vercel.app`

Settings: `RUN_MODE=local` (default off Vercel) runs tests inside the API server itself, so a single
`uvicorn` on one machine still does everything.

## Live demo (about 10 minutes)

The backend includes a **practice website** at `http://localhost:8000/practice`, so the demo never
touches a site without permission. It has a login with lockout after 5 wrong passwords, a private
account page with access control, a search box that escapes script text, and **one deliberate bug**:
on phones the "Get started" buttons push the page wider than the screen.

1. **Test Cases** – show the 10 sample cases (TC-01 to TC-10), click a cell to edit.
2. **Import Excel** – import `samples/sample_test_cases.csv` (or the Excel template from the dialog).
3. **Run Settings** – Functional, UI, Security, Load; Chrome; Desktop + Mobile; 100 users.
4. **Live Run** – watch the robot type and click, then the 100-user load graph.
5. **Report** – Pass/Fail, the failed TC-10 with its screenshot, AI summary, quality targets, **Export PDF**.
6. **Regression** – fix the bug with `http://localhost:8000/practice/__bugs?mobile=0`, click **Re-run**,
   then **History → Compare 2 runs** shows **+1 Fixed**. Turn the bug back on with `?mobile=1`.

Tip: set `HEADLESS=0` in `.env` to show the real browser window during the demo, and keep a saved
report (PDF) as a backup in case the internet fails.

## Writing good test cases

The robot types the project's **test account** (set it in *Edit website*) wherever a step says valid or
correct email/password; the password never goes to the AI. Expected results are checked literally, so
make them observable:

| Good expected result | Checked by |
|---|---|
| Dashboard opens | URL or page shows "dashboard" |
| Error message shown, no login | error text present and no dashboard |
| Account locked message | "locked" appears |
| Login fails, no error details shown | no SQL/stack-trace text on the page |
| Text is cleaned, no script runs | no JavaScript alert fired |
| Access denied (403) or redirect | HTTP 401/403/404, "denied", or sent to login |
| Loads in under 3 seconds | navigation timing |
| Menu and buttons fully visible | no horizontal scroll, nothing cut off |
| Average response under 3 s, errors under 1% | load engine metrics |

A **Reset URL** on the project is called before every test case so each one starts clean (the practice
site uses it to clear lockouts).

## Quality targets (release verdict)

| Metric | Target |
|---|---|
| Pass rate | 95% or more |
| High failures open | 0 |
| Average response time | Under 3 s |
| 95th percentile response | Under 5 s |
| Error rate | Under 1% |

All met → **Go**, otherwise **No-Go**.

## Load testing at scale

The built-in engine runs 50–250 users comfortably on a laptop (`LOAD_MAX_USERS`, `LOAD_MAX_DURATION`
in `.env`). For 500+ users run Locust on a free cloud VM:

```bash
pip install locust
locust -f load/locustfile.py --host https://your-site --users 500 --spawn-rate 50 --run-time 5m --headless
```

## Project structure

```
backend/
  app/
    main.py            FastAPI app, serves the built frontend
    models.py          User, Project, TestCase, Run, Result (SQLAlchemy)
    importer.py        Excel/CSV parsing, column mapping, template
    practice_site.py   demo website at /practice
    report_pdf.py      PDF export
    worker.py          test worker for the hosted site (python -m app.worker)
    storage.py         screenshots/live frames and shared values in the database
    routers/           auth, projects, cases, runs (REST API)
    engine/
      interpreter.py   Claude step interpreter + rule-based fallback
      browser.py       Playwright robot: actions, observations, live frames
      judge.py         Pass/Fail decision (Claude + keyword rules)
      load.py          async load engine
      metrics.py       pass rate, severity, response times, verdict, run compare
      runner.py        run orchestration (background thread per run)
  tests/               pytest: import, interpreter, judge, metrics, API, practice site
api/index.py           Vercel entry point (wraps backend/app/main.py)
vercel.json            Vercel build + routes
frontend/              React + Vite: Login, Projects, Test Cases, Run Settings, Live Run, Report, History
load/locustfile.py     big load tests
samples/               sample test cases (CSV)
```

## API

Interactive docs at **http://localhost:8000/docs**. Main endpoints:

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/auth/register`, `/api/auth/login` | account, returns a token |
| GET/POST | `/api/projects` | websites under test |
| GET/POST | `/api/projects/{id}/cases` | test cases; `PATCH/DELETE /api/cases/{id}` |
| POST | `/api/projects/{id}/import/preview` → `/import/commit` | Excel/CSV import |
| POST | `/api/projects/{id}/runs/preview` | job count and time estimate |
| POST | `/api/projects/{id}/runs` | start a run |
| GET | `/api/runs/{id}/live` | live state (polled every second) |
| GET | `/api/runs/{id}` | full report |
| POST | `/api/runs/{id}/stop`, `/api/runs/{id}/rerun` | stop, regression re-run |
| PATCH | `/api/results/{id}` | tester override |
| GET | `/api/runs/compare?a=&b=` | Fixed / Broke / Same |
| GET | `/api/runs/{id}/pdf` | PDF report |

## Tests

```bash
cd backend && python -m pytest -q
```

GitHub Actions runs the backend tests and the frontend build on every push.

## Risks and fallbacks

| Risk | Fallback |
|---|---|
| AI misreads a step | Every result keeps its screenshot, reason and the robot's actions; the tester can override it |
| Laptop cannot simulate 500 users | Built-in engine for 100–250, Locust on a cloud VM for 500 |
| AI API slow or down | Rule-based interpreter and judge take over automatically |
| Site blocks automated browsers | Demo on the practice site |

## Responsible use

Only test websites you own or have written permission to test. Security checks here are basic
(injection text, script text, URL tampering, lockout, HTTPS) and are not a penetration test.
