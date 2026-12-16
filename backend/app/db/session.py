from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from ..config import get_settings

_url = get_settings().sqlalchemy_url
engine = create_engine(_url, connect_args={"check_same_thread": False} if _url.startswith("sqlite") else {},
                       pool_pre_ping=True, pool_recycle=280)   # serverless Postgres may drop idle connections
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
