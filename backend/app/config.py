"""App settings, read from environment variables or backend/.env."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = Path(os.getenv("DATA_DIR", str(BASE_DIR / "data")))
FILES_DIR = DATA_DIR / "files"          # screenshots, live frames
FILES_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DATA_DIR / 'app.db'}")
SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me-in-production-32b")
TOKEN_HOURS = int(os.getenv("TOKEN_HOURS", "72"))

# Claude (AI step interpreter + judge + summary). Without a key the rule-based
# interpreter and judge are used, so the app still works offline.
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")

# Browser robot
HEADLESS = os.getenv("HEADLESS", "1") != "0"
CHROME_EXECUTABLE = os.getenv("CHROME_EXECUTABLE") or None   # optional system Chrome
ACTION_TIMEOUT_MS = int(os.getenv("ACTION_TIMEOUT_MS", "8000"))

# Load engine limits
LOAD_MAX_USERS = int(os.getenv("LOAD_MAX_USERS", "500"))
LOAD_MAX_DURATION = int(os.getenv("LOAD_MAX_DURATION", "120"))   # seconds

CORS_ORIGINS = [o.strip() for o in os.getenv(
    "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]

FRONTEND_DIST = Path(os.getenv("FRONTEND_DIST", str(BASE_DIR.parent / "frontend" / "dist")))
