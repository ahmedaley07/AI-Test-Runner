from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    projects: Mapped[list["Project"]] = relationship(back_populates="owner", cascade="all, delete-orphan")


class Project(Base):
    """A website under test."""
    __tablename__ = "projects"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    url: Mapped[str] = mapped_column(String(500))
    icon: Mapped[str] = mapped_column(String(30), default="globe")
    # Test account of the site under test (test values only, never real passwords)
    test_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    test_password: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Optional URL called before every test case so each case starts clean
    reset_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    owner: Mapped[User] = relationship(back_populates="projects")
    cases: Mapped[list["TestCase"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", order_by="TestCase.position")
    runs: Mapped[list["Run"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", order_by="Run.id.desc()")


class TestCase(Base):
    __test__ = False  # keep pytest from collecting this class
    __tablename__ = "test_cases"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    case_id: Mapped[str] = mapped_column(String(40))
    scenario: Mapped[str] = mapped_column(Text, default="")
    steps: Mapped[str] = mapped_column(Text, default="")
    expected: Mapped[str] = mapped_column(Text, default="")
    type: Mapped[str] = mapped_column(String(30), default="Functional")
    priority: Mapped[str] = mapped_column(String(10), default="Medium")
    position: Mapped[int] = mapped_column(Integer, default=0)
    ai_plan: Mapped[dict | None] = mapped_column(JSON, nullable=True)   # cached AI actions + checks
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)

    project: Mapped[Project] = relationship(back_populates="cases")


class Run(Base):
    __tablename__ = "runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued|running|done|stopped|error
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    total_jobs: Mapped[int] = mapped_column(Integer, default=0)
    done_jobs: Mapped[int] = mapped_column(Integer, default=0)
    passed: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[int] = mapped_column(Integer, default=0)
    pass_rate: Mapped[float] = mapped_column(Float, default=0.0)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    summary: Mapped[str] = mapped_column(Text, default="")
    verdict: Mapped[str] = mapped_column(String(10), default="")
    error: Mapped[str] = mapped_column(Text, default="")
    live: Mapped[dict] = mapped_column(JSON, default=dict)          # Live Run screen state
    stop_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    lock_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)   # cloud mode: one job at a time
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    project: Mapped[Project] = relationship(back_populates="runs")
    results: Mapped[list["Result"]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="Result.id")


class Result(Base):
    """One executed job: a test case on one browser and screen size (or one load test)."""
    __tablename__ = "results"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    test_case_id: Mapped[int | None] = mapped_column(
        ForeignKey("test_cases.id", ondelete="SET NULL"), nullable=True)
    case_id: Mapped[str] = mapped_column(String(40))
    scenario: Mapped[str] = mapped_column(Text, default="")
    type: Mapped[str] = mapped_column(String(30), default="")
    priority: Mapped[str] = mapped_column(String(10), default="")
    browser: Mapped[str] = mapped_column(String(20), default="")
    screen: Mapped[str] = mapped_column(String(20), default="")
    status: Mapped[str] = mapped_column(String(10), default="Error")  # Pass|Fail|Error
    reason: Mapped[str] = mapped_column(Text, default="")
    screenshot: Mapped[str | None] = mapped_column(String(300), nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    overridden: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    run: Mapped[Run] = relationship(back_populates="results")


class StoredFile(Base):
    """Screenshots and live frames, kept in the database so serverless hosting works."""
    __tablename__ = "stored_files"
    path: Mapped[str] = mapped_column(String(300), primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    content_type: Mapped[str] = mapped_column(String(60), default="image/jpeg")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class KV(Base):
    """Small shared state: worker heartbeat, practice-site counters."""
    __tablename__ = "kv"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)
