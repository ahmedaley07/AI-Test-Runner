"""Create a demo account and the "Practice Store" project with the 10 sample test cases.

    python -m app.seed                 # uses http://localhost:8000
    python -m app.seed --base http://127.0.0.1:8000
"""
import argparse

from sqlalchemy import select

from .auth import hash_password
from .db import SessionLocal, init_db
from .importer import SAMPLE_CASES
from .models import Project, TestCase, User

DEMO_EMAIL = "demo@airunner.dev"
DEMO_PASSWORD = "demo1234"


def seed(base: str = "http://localhost:8000") -> None:
    init_db()
    base = base.rstrip("/")
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == DEMO_EMAIL))
        if not user:
            user = User(name="Ahmed", email=DEMO_EMAIL, password_hash=hash_password(DEMO_PASSWORD))
            db.add(user)
            db.flush()
        project = db.scalar(select(Project).where(Project.user_id == user.id, Project.name == "Practice Store"))
        if not project:
            project = Project(user_id=user.id, name="Practice Store", url=f"{base}/practice", icon="bag",
                              test_email="demo@practice.test", test_password="Demo@123",
                              reset_url=f"{base}/practice/__reset")
            db.add(project)
            db.flush()
            for i, (cid, scen, steps, exp, typ, prio) in enumerate(SAMPLE_CASES, start=1):
                db.add(TestCase(project_id=project.id, case_id=cid, scenario=scen, steps=steps, expected=exp,
                                type=typ, priority=prio, position=i))
        db.commit()
    print(f"Demo account: {DEMO_EMAIL} / {DEMO_PASSWORD}  ->  project 'Practice Store' at {base}/practice")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    seed(ap.parse_args().base)
