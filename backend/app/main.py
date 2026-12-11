import logging

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import update

from . import practice_site
from .config import CORS_ORIGINS, FILES_DIR, FRONTEND_DIST
from .db import SessionLocal, init_db
from .models import Run
from .routers import auth, cases, projects, runs

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

app = FastAPI(title="AI Test Runner", version="1.0.0",
              description="Runs written test cases on a website with an AI-driven browser and reports Pass/Fail.")
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])

app.include_router(auth.router)
app.include_router(projects.router)
app.include_router(cases.router)
app.include_router(runs.router)
app.include_router(practice_site.router)
app.mount("/files", StaticFiles(directory=FILES_DIR), name="files")


@app.on_event("startup")
def startup():
    init_db()
    with SessionLocal() as db:   # runs cut off by a restart can't continue
        db.execute(update(Run).where(Run.status.in_(["queued", "running"]))
                   .values(status="error", error="The server restarted during this run."))
        db.commit()


@app.get("/api/health")
def health():
    return {"ok": True}


# Serve the built React app (frontend/dist) when it exists: one command runs everything.
if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith(("api/", "files/", "practice")):
            raise HTTPException(404)
        f = FRONTEND_DIST / full_path
        if full_path and f.is_file():
            return FileResponse(f)
        return FileResponse(FRONTEND_DIST / "index.html")
