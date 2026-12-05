from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import DB_PATH, ensure_directories


class Base(DeclarativeBase):
    pass


def _make_engine(db_url: str | None = None):
    ensure_directories()
    url = db_url or f"sqlite:///{DB_PATH.as_posix()}"
    engine = create_engine(
        url,
        connect_args={"check_same_thread": False} if url.startswith("sqlite") else {},
        future=True,
    )
    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    return engine


engine = _make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db(target_engine=None) -> None:
    eng = target_engine or engine
    Base.metadata.create_all(bind=eng)
    # Lightweight additive column migration for existing local SQLite databases
    with eng.begin() as conn:
        proj_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(projects)").fetchall()}
        for col, ddl in (
            ("stage_number", "INTEGER DEFAULT 1"),
            ("jurisdiction_pack", "VARCHAR(64) DEFAULT 'UNVERIFIED'"),
            ("engineer_approved_by", "VARCHAR(120)"),
            ("engineer_approved_at", "DATETIME"),
            ("commercial_approved_by", "VARCHAR(120)"),
            ("commercial_approved_at", "DATETIME"),
        ):
            if col not in proj_cols:
                conn.exec_driver_sql(f"ALTER TABLE projects ADD COLUMN {col} {ddl}")
        drw_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(generated_drawings)").fetchall()}
        for col, ddl in (
            ("engineer_signed_by", "VARCHAR(120)"),
            ("engineer_signed_at", "DATETIME"),
            ("signoff_notes", "TEXT DEFAULT ''"),
        ):
            if col not in drw_cols:
                conn.exec_driver_sql(f"ALTER TABLE generated_drawings ADD COLUMN {col} {ddl}")


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
