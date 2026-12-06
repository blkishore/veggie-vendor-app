"""Unified Database Operations Pipeline (Turso / SQLite / PostgreSQL + MongoDB Atlas).

Provides a single CLI and importable API for:
  - status:       Inspect connectivity, pending migrations, indexes, and row/doc counts.
  - migrate:      Apply Python + .sql schema migrations and sync MongoDB unique indexes.
  - run-sql:      Execute a .sql script file (read-only safe by default; --yes for writes).
  - delete-user:  Safely remove one user (or role) and dependent rows across MongoDB + SQL.
  - reset-users:  Safely clear all user accounts and transactional data (keeps catalog/RAG).
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from typing import Any
from urllib.parse import urlsplit

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from sqlalchemy import inspect, or_, text  # noqa: E402

import mongo_store  # noqa: E402
import turso_dbapi  # noqa: E402
from app import app as default_flask_app  # noqa: E402
from migrations import (  # noqa: E402
    all_defined_migration_ids,
    execute_sql_script,
    run_migrations,
)
from models import (  # noqa: E402
    Buyer,
    CreditEntry,
    DailyStock,
    DemandRequest,
    DeviceToken,
    KnowledgeChunk,
    NotificationMessage,
    Order,
    OrderEvent,
    OrderItem,
    PasswordResetCode,
    Product,
    SupportFeedback,
    Transaction,
    User,
    Vendor,
    VendorPhoto,
    VendorProduct,
    db,
)

STATUS_MODELS = [
    User,
    Vendor,
    Buyer,
    Product,
    VendorProduct,
    DailyStock,
    Order,
    OrderItem,
    OrderEvent,
    DemandRequest,
    Transaction,
    CreditEntry,
    VendorPhoto,
    NotificationMessage,
    DeviceToken,
    PasswordResetCode,
    SupportFeedback,
    KnowledgeChunk,
]

# Foreign-key-safe deletion order for user-owned data (preserves products, knowledge_chunks, schema_migrations).
USER_OWNED_MODELS = [
    OrderEvent,
    OrderItem,
    Order,
    DemandRequest,
    DailyStock,
    VendorProduct,
    VendorPhoto,
    Transaction,
    CreditEntry,
    NotificationMessage,
    DeviceToken,
    PasswordResetCode,
    SupportFeedback,
    Buyer,
    Vendor,
    User,
]


def _describe_sql_backend(flask_app) -> dict[str, str]:
    """Return non-secret description of the active SQL database backend."""
    raw_url = os.environ.get("DATABASE_URL", "").strip()
    configured_uri = str(flask_app.config.get("SQLALCHEMY_DATABASE_URI", "") or "")
    if flask_app.config.get("TESTING") and configured_uri:
        effective = configured_uri
    else:
        effective = raw_url if raw_url else configured_uri

    if turso_dbapi.is_turso_url(effective):
        parsed = urlsplit(effective)
        return {
            "backend": "turso-libsql",
            "target": parsed.hostname or "turso",
        }

    if effective.startswith("postgresql") or effective.startswith("postgres"):
        parsed = urlsplit(effective)
        db_path = (parsed.path or "").lstrip("/")
        host = parsed.hostname or "localhost"
        return {
            "backend": "postgresql",
            "target": f"{host}/{db_path}" if db_path else host,
        }

    target = effective or configured_uri or "sqlite:///veggie_app.db"
    if target.startswith("sqlite:///"):
        target = target[len("sqlite:///"):]
    return {"backend": "sqlite", "target": target}


def status_report(flask_app=None) -> dict[str, Any]:
    """Collect SQL and MongoDB connectivity, migration status, and record counts."""
    target_app = flask_app or default_flask_app
    sql_meta = _describe_sql_backend(target_app)
    defined_ids = all_defined_migration_ids()
    sql_info: dict[str, Any] = {
        **sql_meta,
        "connected": False,
        "applied_migrations": [],
        "pending_migrations": list(defined_ids),
        "counts": {},
    }

    with target_app.app_context():
        try:
            db.session.execute(text("SELECT 1"))
            sql_info["connected"] = True
            existing_tables = set(inspect(db.engine).get_table_names())

            if "schema_migrations" in existing_tables:
                rows = db.session.execute(
                    text("SELECT id FROM schema_migrations ORDER BY id ASC")
                ).fetchall()
                applied = [str(r[0]) for r in rows]
                applied_set = set(applied)
                sql_info["applied_migrations"] = applied
                sql_info["pending_migrations"] = [
                    mid for mid in defined_ids if mid not in applied_set
                ]

            counts: dict[str, int] = {}
            for model in STATUS_MODELS:
                table = model.__tablename__
                if table in existing_tables:
                    counts[table] = int(db.session.query(model).count())
            sql_info["counts"] = counts
        except Exception as exc:
            sql_info["error"] = str(exc)

    return {
        "mode": "dual-db (MongoDB + SQL)" if mongo_store.is_enabled() else "single-db (SQL only)",
        "sql": sql_info,
        "mongodb": mongo_store.get_status(),
    }


def run_db_migrations(flask_app=None, sql_migrations_dir: str | None = None) -> dict[str, Any]:
    """Apply Python + .sql migrations and synchronize MongoDB unique indexes."""
    target_app = flask_app or default_flask_app
    applied_sql = run_migrations(target_app, sql_migrations_dir=sql_migrations_dir)

    mongo_indexes: dict[str, list[str]] | None = None
    mongo_enabled = mongo_store.is_enabled()
    if mongo_enabled:
        mongo_indexes = mongo_store.ensure_indexes(force=True)

    return {
        "sql": _describe_sql_backend(target_app),
        "applied_sql_migrations": applied_sql,
        "total_defined_migrations": len(all_defined_migration_ids(sql_migrations_dir)),
        "mongo_enabled": mongo_enabled,
        "mongo_indexes": mongo_indexes or {},
    }


def _resolve_sql_file_path(file_path: str) -> str:
    raw = (file_path or "").strip()
    if not raw:
        raise ValueError("SQL file path is required")
    candidates = [raw, os.path.join(BACKEND_DIR, raw)]
    for candidate in candidates:
        if os.path.isfile(candidate):
            if not candidate.lower().endswith(".sql"):
                raise ValueError("Only .sql files can be executed with run-sql")
            return os.path.abspath(candidate)
    raise ValueError(f"SQL file not found: {raw}")


def run_sql_script_file(
    file_path: str,
    yes: bool = False,
    flask_app=None,
) -> dict[str, Any]:
    """Execute a .sql file against the active SQL database."""
    resolved = _resolve_sql_file_path(file_path)
    with open(resolved, "r", encoding="utf-8") as fh:
        sql_text = fh.read()

    target_app = flask_app or default_flask_app
    with target_app.app_context():
        stmt_results = execute_sql_script(sql_text, allow_writes=yes)

    return {
        "file": resolved,
        "sql": _describe_sql_backend(target_app),
        "statements_executed": len(stmt_results),
        "results": stmt_results,
    }


def _delete_where(model, condition) -> int:
    if condition is None:
        return 0
    return int(db.session.query(model).filter(condition).delete(synchronize_session=False))


def _combine_or(conditions: list[Any]):
    valid = [c for c in conditions if c is not None]
    if not valid:
        return None
    if len(valid) == 1:
        return valid[0]
    return or_(*valid)


def delete_user_records(
    phone: str,
    role: str | None = None,
    yes: bool = False,
    flask_app=None,
) -> dict[str, Any]:
    """Safely delete user account(s), profile(s), and dependent rows by phone (and optional role)."""
    if not yes:
        raise ValueError("Refusing destructive delete-user without yes=True / --yes")

    clean_phone = (phone or "").strip()
    if not clean_phone:
        raise ValueError("phone is required")

    clean_role = (role or "").strip().lower() or None
    if clean_role == "all":
        clean_role = None
    if clean_role not in (None, "vendor", "customer"):
        raise ValueError("role must be vendor, customer, or all")

    target_app = flask_app or default_flask_app

    mongo_result: dict[str, Any] | None = None
    mongo_user_ids: list[int] = []
    mongo_vendor_ids: list[int] = []
    mongo_buyer_ids: list[int] = []
    if mongo_store.is_enabled():
        mongo_result = mongo_store.delete_accounts_by_phone(clean_phone, role=clean_role)
        mongo_user_ids = mongo_result["user_ids"]
        mongo_vendor_ids = mongo_result["vendor_ids"]
        mongo_buyer_ids = mongo_result["buyer_ids"]

    sql_deleted: dict[str, int] = {}
    with target_app.app_context():
        existing_tables = set(inspect(db.engine).get_table_names())

        user_q = User.query.filter(User.phone == clean_phone)
        if clean_role:
            user_q = user_q.filter(User.role == clean_role)
        sql_users = user_q.all()
        user_ids = sorted({int(u.id) for u in sql_users} | set(mongo_user_ids))

        vendor_ids: list[int] = []
        if clean_role in (None, "vendor"):
            v_conds = [Vendor.phone == clean_phone]
            if user_ids:
                v_conds.append(Vendor.user_id.in_(user_ids))
            if mongo_vendor_ids:
                v_conds.append(Vendor.id.in_(mongo_vendor_ids))
            vendors = Vendor.query.filter(or_(*v_conds)).all()
            vendor_ids = sorted({int(v.id) for v in vendors} | set(mongo_vendor_ids))
            user_ids = sorted(set(user_ids) | {int(v.user_id) for v in vendors if v.user_id})

        buyer_ids: list[int] = []
        if clean_role in (None, "customer"):
            b_conds = [Buyer.phone == clean_phone]
            if user_ids:
                b_conds.append(Buyer.user_id.in_(user_ids))
            if mongo_buyer_ids:
                b_conds.append(Buyer.id.in_(mongo_buyer_ids))
            buyers = Buyer.query.filter(or_(*b_conds)).all()
            buyer_ids = sorted({int(b.id) for b in buyers} | set(mongo_buyer_ids))
            user_ids = sorted(set(user_ids) | {int(b.user_id) for b in buyers if b.user_id})

        order_ids: list[int] = []
        if "orders" in existing_tables and (vendor_ids or buyer_ids):
            o_cond = _combine_or([
                Order.vendor_id.in_(vendor_ids) if vendor_ids else None,
                Order.buyer_id.in_(buyer_ids) if buyer_ids else None,
            ])
            order_ids = [
                int(row[0])
                for row in db.session.query(Order.id).filter(o_cond).all()
            ]

        if "order_events" in existing_tables and order_ids:
            sql_deleted["order_events"] = _delete_where(OrderEvent, OrderEvent.order_id.in_(order_ids))
        if "order_items" in existing_tables and order_ids:
            sql_deleted["order_items"] = _delete_where(OrderItem, OrderItem.order_id.in_(order_ids))
        if "orders" in existing_tables and order_ids:
            sql_deleted["orders"] = _delete_where(Order, Order.id.in_(order_ids))

        if "demand_requests" in existing_tables and (vendor_ids or buyer_ids):
            cond = _combine_or([
                DemandRequest.vendor_id.in_(vendor_ids) if vendor_ids else None,
                DemandRequest.buyer_id.in_(buyer_ids) if buyer_ids else None,
            ])
            sql_deleted["demand_requests"] = _delete_where(DemandRequest, cond)

        if "daily_stock" in existing_tables and vendor_ids:
            sql_deleted["daily_stock"] = _delete_where(DailyStock, DailyStock.vendor_id.in_(vendor_ids))
        if "vendor_products" in existing_tables and vendor_ids:
            sql_deleted["vendor_products"] = _delete_where(VendorProduct, VendorProduct.vendor_id.in_(vendor_ids))
        if "vendor_photos" in existing_tables and vendor_ids:
            sql_deleted["vendor_photos"] = _delete_where(VendorPhoto, VendorPhoto.vendor_id.in_(vendor_ids))

        if "transactions" in existing_tables and (vendor_ids or buyer_ids):
            cond = _combine_or([
                Transaction.vendor_id.in_(vendor_ids) if vendor_ids else None,
                Transaction.buyer_id.in_(buyer_ids) if buyer_ids else None,
            ])
            sql_deleted["transactions"] = _delete_where(Transaction, cond)

        if "credit_entries" in existing_tables and vendor_ids:
            sql_deleted["credit_entries"] = _delete_where(
                CreditEntry, CreditEntry.vendor_id.in_(vendor_ids)
            )

        if "notifications" in existing_tables and (user_ids or vendor_ids):
            cond = _combine_or([
                NotificationMessage.user_id.in_(user_ids) if user_ids else None,
                NotificationMessage.vendor_id.in_(vendor_ids) if vendor_ids else None,
            ])
            sql_deleted["notifications"] = _delete_where(NotificationMessage, cond)

        if "device_tokens" in existing_tables and user_ids:
            sql_deleted["device_tokens"] = _delete_where(DeviceToken, DeviceToken.user_id.in_(user_ids))

        if "password_reset_codes" in existing_tables:
            cond = _combine_or([
                PasswordResetCode.user_id.in_(user_ids) if user_ids else None,
                PasswordResetCode.phone == clean_phone if clean_role is None else None,
            ])
            if cond is not None:
                sql_deleted["password_reset_codes"] = _delete_where(PasswordResetCode, cond)

        if "support_feedback" in existing_tables and user_ids:
            sql_deleted["support_feedback"] = _delete_where(
                SupportFeedback, SupportFeedback.user_id.in_(user_ids)
            )

        if "buyers" in existing_tables and vendor_ids:
            db.session.query(Buyer).filter(Buyer.preferred_vendor_id.in_(vendor_ids)).update(
                {Buyer.preferred_vendor_id: None}, synchronize_session=False
            )

        if "buyers" in existing_tables and buyer_ids:
            sql_deleted["buyers"] = _delete_where(Buyer, Buyer.id.in_(buyer_ids))
        if "vendors" in existing_tables and vendor_ids:
            sql_deleted["vendors"] = _delete_where(Vendor, Vendor.id.in_(vendor_ids))
        if "users" in existing_tables and user_ids:
            sql_deleted["users"] = _delete_where(User, User.id.in_(user_ids))

        db.session.commit()

    return {
        "phone": clean_phone,
        "role": clean_role or "all",
        "sql_deleted": sql_deleted,
        "mongo_deleted": mongo_result["deleted"] if mongo_result else None,
    }


def _reset_local_sqlite_fallback(active_sql_meta: dict[str, str]) -> dict[str, int] | None:
    """Clear user-owned rows in local backend/instance/veggie_app.db if distinct from active SQL."""
    sqlite_path = os.path.join(BACKEND_DIR, "instance", "veggie_app.db")
    if not os.path.exists(sqlite_path):
        return None
    if active_sql_meta["backend"] == "sqlite":
        active_target = os.path.abspath(active_sql_meta["target"])
        if active_target == os.path.abspath(sqlite_path):
            return None

    conn = sqlite3.connect(sqlite_path)
    deleted: dict[str, int] = {}
    try:
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        for model in USER_OWNED_MODELS:
            table = model.__tablename__
            if table in tables:
                cur = conn.execute(f'DELETE FROM "{table}"')
                deleted[table] = int(cur.rowcount if cur.rowcount != -1 else 0)
        conn.commit()
    finally:
        conn.close()
    return deleted


def reset_all_users(
    yes: bool = False,
    include_local_sqlite: bool = False,
    flask_app=None,
) -> dict[str, Any]:
    """Delete all user, vendor, buyer, and operational rows (preserves products & knowledge_chunks)."""
    if not yes:
        raise ValueError("Refusing destructive reset-users without yes=True / --yes")

    target_app = flask_app or default_flask_app
    sql_meta = _describe_sql_backend(target_app)

    mongo_deleted: dict[str, int] | None = None
    if mongo_store.is_enabled():
        mongo_deleted = mongo_store.reset_all_accounts()

    sql_deleted: dict[str, int] = {}
    with target_app.app_context():
        existing_tables = set(inspect(db.engine).get_table_names())
        for model in USER_OWNED_MODELS:
            table = model.__tablename__
            if table in existing_tables:
                sql_deleted[table] = int(db.session.query(model).delete(synchronize_session=False))
        db.session.commit()

    local_sqlite_deleted = (
        _reset_local_sqlite_fallback(sql_meta) if include_local_sqlite else None
    )

    return {
        "sql": sql_meta,
        "sql_deleted": sql_deleted,
        "mongo_deleted": mongo_deleted,
        "local_sqlite_deleted": local_sqlite_deleted,
        "preserved_tables": ["products", "knowledge_chunks", "schema_migrations"],
    }


def _print_result(data: dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, indent=2, sort_keys=False, default=str))
        return

    if "statements_executed" in data and "results" in data:
        sql = data["sql"]
        print(f"SQL File: {data['file']}")
        print(f"Target: {sql['backend']} ({sql['target']}) | statements={data['statements_executed']}")
        for item in data["results"]:
            print(f"  [{item['statement_index']}] {item['preview']}")
            if item["type"] == "query":
                print(f"      -> {item['row_count']} row(s)")
                for row in item["rows"]:
                    print(f"      {row}")
            else:
                print(f"      -> {item['affected_rows']} row(s) affected")
        return

    if "sql" in data and "mongodb" in data:
        sql = data["sql"]
        mongo = data["mongodb"]
        print(f"DB Mode: {data['mode']}")
        print(f"SQL: {sql['backend']} ({sql['target']}) | connected={sql['connected']}")
        print(
            f"  Migrations: {len(sql['applied_migrations'])} applied, "
            f"{len(sql['pending_migrations'])} pending"
        )
        if sql["pending_migrations"]:
            print(f"  Pending IDs: {', '.join(sql['pending_migrations'])}")
        print(f"  SQL Counts: {sql['counts']}")
        if mongo.get("enabled"):
            print(f"MongoDB: db={mongo.get('database')} | connected={mongo.get('connected')}")
            if mongo.get("counts") is not None:
                print(f"  Mongo Counts: {mongo['counts']}")
            if mongo.get("indexes") is not None:
                print(f"  Mongo Indexes: {mongo['indexes']}")
            if mongo.get("error"):
                print(f"  Mongo Error: {mongo['error']}")
        else:
            print("MongoDB: disabled (MONGODB_URI unset or test mode)")
        return

    print(json.dumps(data, indent=2, sort_keys=False, default=str))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Veggie Vendor Unified Database Pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    p_status = sub.add_parser("status", help="Inspect SQL + MongoDB health, migrations, and counts")
    p_status.add_argument("--json", action="store_true", help="Emit JSON output")

    p_migrate = sub.add_parser("migrate", help="Apply Python + .sql migrations and ensure MongoDB indexes")
    p_migrate.add_argument("--json", action="store_true", help="Emit JSON output")

    p_run_sql = sub.add_parser(
        "run-sql",
        help="Execute a .sql script file (SELECT safe by default; --yes required for writes/DDL)",
    )
    p_run_sql.add_argument("--file", required=True, help="Path to .sql script file")
    p_run_sql.add_argument("--yes", action="store_true", help="Confirm write or DDL SQL statements")
    p_run_sql.add_argument("--json", action="store_true", help="Emit JSON output")

    p_del = sub.add_parser("delete-user", help="Delete one user/role and dependent rows by phone")
    p_del.add_argument("--phone", required=True, help="Account phone number")
    p_del.add_argument(
        "--role",
        default="all",
        choices=["all", "vendor", "customer"],
        help="Optional role scope (defaults to all roles sharing the phone)",
    )
    p_del.add_argument("--yes", action="store_true", help="Confirm deletion")
    p_del.add_argument("--json", action="store_true", help="Emit JSON output")

    p_reset = sub.add_parser(
        "reset-users",
        help="Delete all users, profiles, and user-owned rows (preserves products & RAG chunks)",
    )
    p_reset.add_argument("--yes", action="store_true", help="Confirm full user reset")
    p_reset.add_argument(
        "--include-local-sqlite",
        action="store_true",
        help="Also clear backend/instance/veggie_app.db if distinct from active SQL DB",
    )
    p_reset.add_argument("--json", action="store_true", help="Emit JSON output")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "status":
            result = status_report()
            _print_result(result, as_json=args.json)
            sql_ok = bool(result["sql"].get("connected"))
            mongo_ok = not result["mongodb"].get("enabled") or bool(result["mongodb"].get("connected"))
            return 0 if (sql_ok and mongo_ok) else 1

        if args.command == "migrate":
            result = run_db_migrations()
            _print_result(result, as_json=args.json)
            return 0

        if args.command == "run-sql":
            result = run_sql_script_file(file_path=args.file, yes=args.yes)
            _print_result(result, as_json=args.json)
            return 0

        if args.command == "delete-user":
            result = delete_user_records(phone=args.phone, role=args.role, yes=args.yes)
            _print_result(result, as_json=args.json)
            return 0

        if args.command == "reset-users":
            result = reset_all_users(
                yes=args.yes,
                include_local_sqlite=args.include_local_sqlite,
            )
            _print_result(result, as_json=args.json)
            return 0
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
