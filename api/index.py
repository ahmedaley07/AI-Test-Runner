"""Vercel entry point: the FastAPI app from backend/ as one Python serverless function.

Vercel cannot run a browser, so here RUN_MODE=worker: the API queues runs and
`python -m app.worker` (on a laptop or VM, same DATABASE_URL) executes them.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))

from app.main import app  # noqa: E402,F401
