"""Lightweight, idempotent schema migrations for SQLite, Turso, and PostgreSQL."""
from datetime import datetime, timezone
import os
import re
from typing import Any
from sqlalchemy import inspect, text

from models import db

SQL_MIGRATIONS_DIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "sql", "migrations"
)
_READ_ONLY_SQL_PREFIXES = ("SELECT", "WITH", "EXPLAIN", "VALUES")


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


def _migration_004_vendor_payment_qr_url():
    inspector = inspect(db.engine)
    if "vendors" not in inspector.get_table_names():
        return
    cols = {col["name"] for col in inspector.get_columns("vendors")}
    if "payment_qr_url" not in cols:
        with db.engine.begin() as conn:
            conn.execute(text("ALTER TABLE vendors ADD COLUMN payment_qr_url VARCHAR(500)"))


def _migration_005_vendor_product_image_url():
    inspector = inspect(db.engine)
    if "vendor_products" not in inspector.get_table_names():
        return
    cols = {col["name"] for col in inspector.get_columns("vendor_products")}
    if "image_url" not in cols:
        with db.engine.begin() as conn:
            conn.execute(text("ALTER TABLE vendor_products ADD COLUMN image_url VARCHAR(500)"))


def _migration_006_device_tokens():
    db.create_all()


def _migration_007_notifications():
    db.create_all()


def _migration_008_order_tracking():
    inspector = inspect(db.engine)
    if "orders" in inspector.get_table_names():
        cols = {col["name"] for col in inspector.get_columns("orders")}
        with db.engine.begin() as conn:
            if "tracking_code" not in cols:
                conn.execute(text("ALTER TABLE orders ADD COLUMN tracking_code VARCHAR(32)"))
            if "delivery_stage" not in cols:
                conn.execute(text("ALTER TABLE orders ADD COLUMN delivery_stage VARCHAR(40)"))
            if "tracking_note" not in cols:
                conn.execute(text("ALTER TABLE orders ADD COLUMN tracking_note VARCHAR(240)"))
            if "tracking_updated_at" not in cols:
                conn.execute(text("ALTER TABLE orders ADD COLUMN tracking_updated_at DATETIME"))
    db.create_all()


def _migration_009_password_reset_codes():
    db.create_all()


def _migration_010_support_feedback():
    db.create_all()


def _sqlite_users_has_legacy_phone_unique(inspector) -> bool:
    """Return True if SQLite/Turso `users` table still enforces single-column UNIQUE(phone)."""
    for idx in inspector.get_indexes("users"):
        if idx.get("unique") and idx.get("column_names") == ["phone"]:
            return True
    for uc in inspector.get_unique_constraints("users"):
        if uc.get("column_names") == ["phone"]:
            return True
    with db.engine.connect() as conn:
        for row in conn.execute(text("PRAGMA index_list('users')")).fetchall():
            if int(row[2] or 0) == 1:
                idx_name = str(row[1]).replace("'", "''")
                cols = [
                    str(c[2])
                    for c in conn.execute(text(f"PRAGMA index_info('{idx_name}')")).fetchall()
                ]
                if cols == ["phone"]:
                    return True
        ddl_row = conn.execute(
            text("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'users'")
        ).fetchone()
    ddl = str(ddl_row[0] or "") if ddl_row else ""
    return bool(re.search(r"UNIQUE\s*\(\s*\"?phone\"?\s*\)", ddl, re.IGNORECASE))


def _rebuild_sqlite_users_with_phone_role_unique() -> None:
    """Rebuild SQLite/Turso `users` table so uniqueness is (phone, role) while keeping FKs intact."""
    rebuild_sql = (
        "PRAGMA foreign_keys=OFF;\n"
        "BEGIN;\n"
        "DROP TABLE IF EXISTS users_new;\n"
        "CREATE TABLE users_new ("
        "id INTEGER NOT NULL PRIMARY KEY, "
        "name VARCHAR(120) NOT NULL, "
        "phone VARCHAR(20) NOT NULL, "
        "password_hash VARCHAR(255) NOT NULL, "
        "role VARCHAR(20) NOT NULL, "
        "created_at DATETIME, "
        "CONSTRAINT uq_users_phone_role UNIQUE (phone, role)"
        ");\n"
        "INSERT INTO users_new (id, name, phone, password_hash, role, created_at) "
        "SELECT id, name, phone, password_hash, role, created_at FROM users;\n"
        "DROP TABLE users;\n"
        "ALTER TABLE users_new RENAME TO users;\n"
        "CREATE INDEX IF NOT EXISTS ix_users_phone ON users (phone);\n"
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_phone_role ON users (phone, role);\n"
        "COMMIT;\n"
        "PRAGMA foreign_keys=ON;\n"
    )
    raw_conn = db.engine.raw_connection()
    try:
        raw_conn.executescript(rebuild_sql)
    finally:
        raw_conn.close()


def _migration_011_user_phone_role_unique():
    """Replace global users.phone uniqueness with composite (phone, role) uniqueness."""
    inspector = inspect(db.engine)
    if "users" not in inspector.get_table_names():
        return

    dialect = db.engine.dialect.name
    if dialect == "postgresql":
        with db.engine.begin() as conn:
            for uc in inspector.get_unique_constraints("users"):
                if uc.get("column_names") == ["phone"] and uc.get("name"):
                    conn.execute(text(f'ALTER TABLE users DROP CONSTRAINT IF EXISTS "{uc["name"]}"'))
            for idx in inspector.get_indexes("users"):
                if idx.get("unique") and idx.get("column_names") == ["phone"] and idx.get("name"):
                    conn.execute(text(f'DROP INDEX IF EXISTS "{idx["name"]}"'))
            conn.execute(text("ALTER TABLE users DROP CONSTRAINT IF EXISTS users_phone_key"))
            conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_users_phone_role ON users (phone, role)"))
        return

    if not _sqlite_users_has_legacy_phone_unique(inspector):
        with db.engine.begin() as conn:
            conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_users_phone_role ON users (phone, role)"))
        return

    _rebuild_sqlite_users_with_phone_role_unique()


def _migration_012_fix_sqlite_users_phone_role_unique():
    """Ensure SQLite/Turso inline UNIQUE(phone) autoindex is removed on already-migrated DBs."""
    inspector = inspect(db.engine)
    if "users" not in inspector.get_table_names():
        return
    if db.engine.dialect.name == "postgresql":
        return
    if _sqlite_users_has_legacy_phone_unique(inspector):
        _rebuild_sqlite_users_with_phone_role_unique()


MIGRATIONS = [
    ("001_vendor_upi_id", _migration_001_vendor_upi_id),
    ("002_create_missing_tables", _migration_002_create_missing_tables),
    ("003_pgvector_extension", _migration_003_pgvector_extension),
    ("004_vendor_payment_qr_url", _migration_004_vendor_payment_qr_url),
    ("005_vendor_product_image_url", _migration_005_vendor_product_image_url),
    ("006_device_tokens", _migration_006_device_tokens),
    ("007_notifications", _migration_007_notifications),
    ("008_order_tracking", _migration_008_order_tracking),
    ("009_password_reset_codes", _migration_009_password_reset_codes),
    ("010_support_feedback", _migration_010_support_feedback),
    ("011_user_phone_role_unique", _migration_011_user_phone_role_unique),
    ("012_fix_sqlite_users_phone_role_unique", _migration_012_fix_sqlite_users_phone_role_unique),
]


def _strip_leading_sql_comments(stmt: str) -> str:
    """Remove leading whitespace and SQL comments to inspect the command verb."""
    s = stmt.lstrip()
    while s:
        if s.startswith("--"):
            nl = s.find("\n")
            s = "" if nl == -1 else s[nl + 1:].lstrip()
        elif s.startswith("/*"):
            end = s.find("*/")
            s = "" if end == -1 else s[end + 2:].lstrip()
        else:
            break
    return s


def split_sql_statements(sql_text: str) -> list[str]:
    """Split a SQL script into executable statements, ignoring quotes and comments."""
    statements: list[str] = []
    buf: list[str] = []
    n = len(sql_text)
    i = 0
    in_single = False
    in_double = False
    in_line_comment = False
    in_block_comment = False

    while i < n:
        ch = sql_text[i]
        nxt = sql_text[i + 1] if i + 1 < n else ""

        if in_line_comment:
            buf.append(ch)
            if ch == "\n":
                in_line_comment = False
            i += 1
            continue

        if in_block_comment:
            buf.append(ch)
            if ch == "*" and nxt == "/":
                buf.append(nxt)
                in_block_comment = False
                i += 2
            else:
                i += 1
            continue

        if in_single:
            buf.append(ch)
            if ch == "'" and nxt == "'":
                buf.append(nxt)
                i += 2
                continue
            if ch == "'":
                in_single = False
            i += 1
            continue

        if in_double:
            buf.append(ch)
            if ch == '"' and nxt == '"':
                buf.append(nxt)
                i += 2
                continue
            if ch == '"':
                in_double = False
            i += 1
            continue

        if ch == "-" and nxt == "-":
            in_line_comment = True
            buf.append("--")
            i += 2
            continue
        if ch == "/" and nxt == "*":
            in_block_comment = True
            buf.append("/*")
            i += 2
            continue
        if ch == "'":
            in_single = True
            buf.append(ch)
            i += 1
            continue
        if ch == '"':
            in_double = True
            buf.append(ch)
            i += 1
            continue
        if ch == ";":
            candidate = "".join(buf).strip()
            if _strip_leading_sql_comments(candidate):
                statements.append(candidate)
            buf = []
            i += 1
            continue

        buf.append(ch)
        i += 1

    trailing = "".join(buf).strip()
    if _strip_leading_sql_comments(trailing):
        statements.append(trailing)
    return statements


def is_read_only_sql_statement(stmt: str) -> bool:
    """Return True only for non-mutating SELECT/WITH/EXPLAIN queries."""
    cleaned = _strip_leading_sql_comments(stmt)
    if not cleaned:
        return True
    first_word = re.split(r"\s+", cleaned, maxsplit=1)[0].upper()
    return first_word in _READ_ONLY_SQL_PREFIXES


def discover_sql_migrations(migrations_dir: str | None = None) -> list[tuple[str, str]]:
    """Return sorted (migration_id, filepath) pairs from backend/sql/migrations/*.sql."""
    target_dir = migrations_dir or SQL_MIGRATIONS_DIR
    if not os.path.isdir(target_dir):
        return []
    known_python_ids = {mid for mid, _ in MIGRATIONS}
    discovered: list[tuple[str, str]] = []
    for name in sorted(os.listdir(target_dir)):
        if not name.lower().endswith(".sql"):
            continue
        mid = os.path.splitext(name)[0]
        if mid in known_python_ids:
            continue
        discovered.append((mid, os.path.join(target_dir, name)))
    return discovered


def all_defined_migration_ids(migrations_dir: str | None = None) -> list[str]:
    """Return ordered list of Python + .sql migration IDs."""
    return [mid for mid, _ in MIGRATIONS] + [
        mid for mid, _ in discover_sql_migrations(migrations_dir)
    ]


def execute_sql_script(sql_text: str, *, allow_writes: bool = False) -> list[dict[str, Any]]:
    """Execute SQL statements inside a transaction and return per-statement summaries."""
    statements = split_sql_statements(sql_text)
    if not statements:
        raise ValueError("SQL script contains no executable statements")
    if not allow_writes:
        mutating = [s for s in statements if not is_read_only_sql_statement(s)]
        if mutating:
            raise ValueError(
                "SQL script contains write or DDL statements; pass --yes to confirm execution"
            )

    results: list[dict[str, Any]] = []
    with db.engine.begin() as conn:
        for idx, stmt in enumerate(statements, start=1):
            res = conn.exec_driver_sql(stmt)
            preview = _strip_leading_sql_comments(stmt).splitlines()[0][:120]
            if res.returns_rows:
                rows = [dict(row._mapping) for row in res.fetchall()]
                results.append({
                    "statement_index": idx,
                    "preview": preview,
                    "type": "query",
                    "row_count": len(rows),
                    "rows": rows,
                })
            else:
                affected = int(res.rowcount) if res.rowcount is not None and res.rowcount >= 0 else 0
                results.append({
                    "statement_index": idx,
                    "preview": preview,
                    "type": "execute",
                    "affected_rows": affected,
                })
    return results


def run_migrations(flask_app, sql_migrations_dir: str | None = None) -> list[str]:
    """Create missing tables and apply any unapplied Python or .sql migrations."""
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
                done.add(migration_id)
        for migration_id, sql_path in discover_sql_migrations(sql_migrations_dir):
            if migration_id not in done:
                with open(sql_path, "r", encoding="utf-8") as fh:
                    execute_sql_script(fh.read(), allow_writes=True)
                _record_migration(migration_id)
                applied_now.append(migration_id)
                done.add(migration_id)
    return applied_now
