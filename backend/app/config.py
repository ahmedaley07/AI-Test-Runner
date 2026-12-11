"""App settings, read from environment variables or backend/.env."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

IS_VERCEL = bool(os.getenv("VERCEL"))

# On Vercel only /tmp is writable; all real data lives in the database.
DATA_DIR = Path(os.getenv("DATA_DIR", "/tmp/ai-test-runner" if IS_VERCEL else str(BASE_DIR / "data")))
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _db_url(url: str) -> str:
    """Accept plain postgres:// URLs (Neon, Vercel) and use the psycopg 3 driver."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


DATABASE_URL = _db_url(os.getenv("DATABASE_URL", f"sqlite:///{DATA_DIR / 'app.db'}"))

# Cloud browser (Browserless). With a token, tests run in a hosted Chrome, so nothing
# has to be installed on the tester's computer.
BROWSERLESS_TOKEN = os.getenv("BROWSERLESS_TOKEN", "").strip()
BROWSERLESS_REGION = os.getenv("BROWSERLESS_REGION", "sfo")           # sfo | lon | ams
BROWSER_WS_ENDPOINT = os.getenv("BROWSER_WS_ENDPOINT", "").strip() or (
    f"wss://production-{BROWSERLESS_REGION}.browserless.io?token={BROWSERLESS_TOKEN}&timeout=120000"
    if BROWSERLESS_TOKEN else "")

# local  = the API server runs tests itself in a background thread (one machine)
# worker = the API only queues runs; `python -m app.worker` (e.g. on a laptop) runs them
# cloud  = serverless: the open Live Run page asks the API to run one test at a time, and
#          each test drives the cloud browser (BROWSER_WS_ENDPOINT). Used on Vercel.
RUN_MODE = os.getenv("RUN_MODE") or ("cloud" if IS_VERCEL and BROWSER_WS_ENDPOINT
                                     else "worker" if IS_VERCEL else "local")
SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me-in-production-32b")
TOKEN_HOURS = int(os.getenv("TOKEN_HOURS", "72"))

# Claude (AI step interpreter + judge + summary). Without a key the rule-based
# interpreter and judge are used, so the app still works offline.
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")
# OpenRouter (OpenAI-compatible; has free models). Used when ANTHROPIC_API_KEY is empty.
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
# Groq (OpenAI-compatible, free tier): backup when OpenRouter's daily free limit is used up
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODELS = [m.strip() for m in os.getenv(
    "GROQ_MODELS", "openai/gpt-oss-120b,openai/gpt-oss-20b,llama-3.3-70b-versatile").split(",") if m.strip()]
OPENROUTER_MODELS = [m.strip() for m in os.getenv(
    "OPENROUTER_MODELS",
    "nvidia/nemotron-3.5-super-vl:free,nvidia/nemotron-3-ultra-550b-a55b:free,openrouter/free").split(",") if m.strip()]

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
