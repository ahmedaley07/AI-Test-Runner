from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import NullPool

from .config import DATABASE_URL, IS_VERCEL

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
kwargs = {"poolclass": NullPool} if IS_VERCEL else {"pool_pre_ping": True}
engine = create_engine(DATABASE_URL, connect_args=connect_args, **kwargs)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    from . import models  # noqa: F401  (registers tables)
    Base.metadata.create_all(bind=engine)
