"""Lightweight, idempotent schema migrations for SQLite and PostgreSQL."""
from datetime import datetime, timezone
from sqlalchemy import inspect, text

from models import db


def _ensure_migrations_table():
    with db.engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "id VARCHAR(120) PRIMARY KEY, "
                "applied_at VARCHAR(64) NOT NULL"
                ")"
            )
        )


def _applied_migrations() -> set[str]:
    with db.engine.connect() as conn:
        rows = conn.execute(text("SELECT id FROM schema_migrations")).fetchall()
    return {row[0] for row in rows}


def _record_migration(migration_id: str):
    now = datetime.now(timezone.utc).isoformat()
    with db.engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO schema_migrations (id, applied_at) VALUES (:id, :ts)"
            ),
            {"id": migration_id, "ts": now},
        )


def _migration_001_vendor_upi_id():
    inspector = inspect(db.engine)
    if "vendors" not in inspector.get_table_names():
        return
    cols = {col["name"] for col in inspector.get_columns("vendors")}
    if "upi_id" not in cols:
        with db.engine.begin() as conn:
            conn.execute(text("ALTER TABLE vendors ADD COLUMN upi_id VARCHAR(100)"))


def _migration_002_create_missing_tables():
    db.create_all()


def _migration_003_pgvector_extension():
    if db.engine.dialect.name != "postgresql":
        return
    try:
        with db.engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            inspector = inspect(db.engine)
            if "knowledge_chunks" in inspector.get_table_names():
                cols = {c["name"] for c in inspector.get_columns("knowledge_chunks")}
                if "embedding_vec" not in cols:
                    conn.execute(text("ALTER TABLE knowledge_chunks ADD COLUMN embedding_vec vector(128)"))
    except Exception:
        pass


MIGRATIONS = [
    ("001_vendor_upi_id", _migration_001_vendor_upi_id),
    ("002_create_missing_tables", _migration_002_create_missing_tables),
    ("003_pgvector_extension", _migration_003_pgvector_extension),
]


def run_migrations(flask_app) -> list[str]:
    """Create missing tables and apply any unapplied incremental migrations."""
    applied_now: list[str] = []
    with flask_app.app_context():
        db.create_all()
        _ensure_migrations_table()
        done = _applied_migrations()
        for migration_id, fn in MIGRATIONS:
            if migration_id not in done:
                fn()
                _record_migration(migration_id)
                applied_now.append(migration_id)
    return applied_now
