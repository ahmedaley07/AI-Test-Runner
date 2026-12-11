import logging

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import update

from . import practice_site, storage
from .config import CORS_ORIGINS, FRONTEND_DIST, RUN_MODE
from .db import SessionLocal, init_db
from .models import Run
from .routers import auth, cases, projects, runs

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)

app = FastAPI(title="AI Test Runner", version="1.1.0",
              description="Runs written test cases on a website with an AI-driven browser and reports Pass/Fail.")
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])

app.include_router(auth.router)
app.include_router(projects.router)
app.include_router(cases.router)
app.include_router(runs.router)
app.include_router(practice_site.router)

# Serverless platforms may skip startup events, so create tables at import time.
init_db()


@app.on_event("startup")
def startup():
    if RUN_MODE == "local":   # in local mode runs live in this process; a restart cuts them off
        with SessionLocal() as db:
            db.execute(update(Run).where(Run.status.in_(["queued", "running"]))
                       .values(status="error", error="The server restarted during this run."))
            db.commit()


@app.get("/api/health")
def health():
    return {"ok": True, "run_mode": RUN_MODE}


@app.get("/files/{path:path}", include_in_schema=False)
def files(path: str):
    """Screenshots and live frames are stored in the database."""
    f = storage.load_file(path)
    if not f:
        raise HTTPException(404, "File not found")
    live = path.endswith("live.jpg")
    return Response(f.data, media_type=f.content_type,
                    headers={"Cache-Control": "no-store" if live else "public, max-age=31536000, immutable"})


# Serve the built React app (frontend/dist) when it exists: one command runs everything.
if FRONTEND_DIST.exists() and (FRONTEND_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith(("api/", "files/", "practice")):
            raise HTTPException(404)
        f = FRONTEND_DIST / full_path
        if full_path and f.is_file():
            return FileResponse(f)
        return FileResponse(FRONTEND_DIST / "index.html")
