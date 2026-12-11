"""Files (screenshots, live frames) and small shared values stored in the database."""
from sqlalchemy import delete

from .db import SessionLocal
from .models import KV, StoredFile, now


def save_file(path: str, data: bytes, content_type: str = "image/jpeg") -> None:
    with SessionLocal() as db:
        f = db.get(StoredFile, path)
        if f:
            f.data, f.content_type, f.updated_at = data, content_type, now()
        else:
            db.add(StoredFile(path=path, data=data, content_type=content_type))
        db.commit()


def load_file(path: str) -> StoredFile | None:
    with SessionLocal() as db:
        return db.get(StoredFile, path)


def delete_prefix(prefix: str) -> None:
    with SessionLocal() as db:
        db.execute(delete(StoredFile).where(StoredFile.path.like(prefix + "%")))
        db.commit()


def get_value(key: str, default=None):
    with SessionLocal() as db:
        row = db.get(KV, key)
        return dict(row.value) if row and row.value is not None else default


def set_value(key: str, value: dict) -> None:
    with SessionLocal() as db:
        row = db.get(KV, key)
        if row:
            row.value, row.updated_at = value, now()
        else:
            db.add(KV(key=key, value=value))
        db.commit()
