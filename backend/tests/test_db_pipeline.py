from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from werkzeug.security import generate_password_hash

import db_pipeline
import migrations
import mongo_store
from models import (
    Buyer,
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
    VendorProduct,
    db,
)


def _seed_sample_state():
    tomato = Product(name="Tomato", unit="kg")
    db.session.add(tomato)
    db.session.add(
        KnowledgeChunk(
            doc_id="guide-1",
            chunk_index=0,
            title="Storage Tip",
            category="storage",
            content="Keep tomatoes cool.",
        )
    )

    u_vendor = User(
        name="Same Phone Vendor",
        phone="9876543210",
        password_hash=generate_password_hash("pass1"),
        role="vendor",
    )
    u_buyer = User(
        name="Same Phone Customer",
        phone="9876543210",
        password_hash=generate_password_hash("pass2"),
        role="customer",
    )
    u_other_vendor = User(
        name="Other Vendor",
        phone="9111111111",
        password_hash=generate_password_hash("pass3"),
        role="vendor",
    )
    db.session.add_all([u_vendor, u_buyer, u_other_vendor])
    db.session.flush()

    v1 = Vendor(user_id=u_vendor.id, name="Raju Stall", phone="9876543210")
    v2 = Vendor(user_id=u_other_vendor.id, name="Kala Stall", phone="9111111111")
    db.session.add_all([v1, v2])
    db.session.flush()

    b1 = Buyer(
        user_id=u_buyer.id,
        name="Anitha",
        phone="9876543210",
        preferred_vendor_id=v1.id,
    )
    db.session.add(b1)
    db.session.flush()

    db.session.add(
        VendorProduct(vendor_id=v1.id, product_id=tomato.id, price=40.0, stock=15.0)
    )
    db.session.add(
        DailyStock(
            vendor_id=v1.id,
            product_id=tomato.id,
            stock_date=date.today(),
            purchased_qty=10,
            unit_cost=25,
            sold_qty=4,
            unit_price=40,
        )
    )
    db.session.add(
        DemandRequest(
            buyer_id=b1.id,
            vendor_id=v1.id,
            product_id=tomato.id,
            quantity=2.0,
            requested_for_date=date.today() + timedelta(days=1),
        )
    )
    order = Order(vendor_id=v1.id, buyer_id=b1.id, total_amount=80.0, status="pending")
    db.session.add(order)
    db.session.flush()

    db.session.add(
        OrderItem(order_id=order.id, product_id=tomato.id, quantity=2.0, unit_price=40.0)
    )
    db.session.add(
        OrderEvent(order_id=order.id, stage="placed", title="Placed", actor_role="customer")
    )
    db.session.add(Transaction(vendor_id=v1.id, buyer_id=b1.id, amount=80.0, mode="upi"))
    db.session.add_all([
        NotificationMessage(
            user_id=u_buyer.id,
            role="customer",
            category="order_update",
            title="Order placed",
            body="Your order was placed",
            order_id=order.id,
            vendor_id=v1.id,
        ),
        NotificationMessage(
            user_id=u_vendor.id,
            role="vendor",
            category="new_order",
            title="New order",
            body="You got an order",
            order_id=order.id,
            vendor_id=v1.id,
        ),
        DeviceToken(user_id=u_buyer.id, role="customer", token="fcm-token-1", platform="android"),
        PasswordResetCode(
            user_id=u_buyer.id,
            phone="9876543210",
            code_hash="hash",
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
        ),
        SupportFeedback(
            user_id=u_vendor.id,
            user_name="Raju Stall",
            user_phone="9876543210",
            role="vendor",
            category="suggestion",
            message="Make buttons bigger",
        ),
    ])
    db.session.commit()


def test_status_and_migrate_and_secret_redaction(app, monkeypatch):
    expected_total = len(db_pipeline.all_defined_migration_ids())
    before = db_pipeline.status_report(app)
    assert before["sql"]["connected"] is True
    assert len(before["sql"]["pending_migrations"]) == expected_total

    sync_calls = []
    monkeypatch.setattr(mongo_store, "is_enabled", lambda: True)
    monkeypatch.setattr(
        mongo_store,
        "ensure_indexes",
        lambda force=False: sync_calls.append(force) or {"users": ["_id_", "phone_1_role_1"]},
    )
    monkeypatch.setattr(
        mongo_store,
        "get_status",
        lambda: {"enabled": True, "connected": True, "database": "veggie_vendor", "counts": {"users": 0}},
    )

    mig_res = db_pipeline.run_db_migrations(app)
    assert len(mig_res["applied_sql_migrations"]) == expected_total
    assert mig_res["mongo_enabled"] is True
    assert sync_calls == [True]

    after = db_pipeline.status_report(app)
    assert after["sql"]["pending_migrations"] == []
    assert len(after["sql"]["applied_migrations"]) == expected_total

    # Verify PostgreSQL credentials are never leaked in _describe_sql_backend
    monkeypatch.setenv("DATABASE_URL", "postgresql://secretuser:topsecretpass@db.example.com:5432/veggiedb")
    app.config["TESTING"] = False
    try:
        desc = db_pipeline._describe_sql_backend(app)
        assert desc["backend"] == "postgresql"
        assert "topsecretpass" not in desc["target"]
        assert "secretuser" not in desc["target"]
        assert desc["target"] == "db.example.com/veggiedb"
    finally:
        app.config["TESTING"] = True


def test_delete_user_by_role_and_reset_users(app, monkeypatch):
    with app.app_context():
        _seed_sample_state()

    with pytest.raises(ValueError):
        db_pipeline.delete_user_records("9876543210", yes=False, flask_app=app)
    with pytest.raises(ValueError):
        db_pipeline.reset_all_users(yes=False, flask_app=app)

    # CLI refuses destructive action without --yes
    assert db_pipeline.main(["delete-user", "--phone", "9876543210"]) == 2
    assert db_pipeline.main(["reset-users"]) == 2

    # Delete ONLY the customer role for shared phone 9876543210
    del_cust = db_pipeline.delete_user_records(
        "9876543210", role="customer", yes=True, flask_app=app
    )
    assert del_cust["sql_deleted"]["users"] == 1
    assert del_cust["sql_deleted"]["buyers"] == 1
    assert del_cust["sql_deleted"]["orders"] == 1
    assert del_cust["sql_deleted"]["order_events"] == 1

    with app.app_context():
        # Vendor sharing the same phone MUST still exist
        assert User.query.filter_by(phone="9876543210", role="vendor").count() == 1
        assert Vendor.query.filter_by(phone="9876543210").count() == 1
        assert Buyer.query.filter_by(phone="9876543210").count() == 0
        # Product and RAG knowledge MUST survive
        assert Product.query.count() == 1
        assert KnowledgeChunk.query.count() == 1

    # Now delete the vendor role for 9876543210
    del_vend = db_pipeline.delete_user_records(
        "9876543210", role="vendor", yes=True, flask_app=app
    )
    assert del_vend["sql_deleted"]["users"] == 1
    assert del_vend["sql_deleted"]["vendors"] == 1
    assert del_vend["sql_deleted"]["vendor_products"] == 1
    assert del_vend["sql_deleted"]["daily_stock"] == 1

    with app.app_context():
        # Other vendor must still exist
        assert Vendor.query.filter_by(phone="9111111111").count() == 1
        assert User.query.filter_by(phone="9111111111").count() == 1

    # Mock MongoDB enabled and test reset_all_users
    mongo_reset_called = []
    monkeypatch.setattr(mongo_store, "is_enabled", lambda: True)
    monkeypatch.setattr(
        mongo_store,
        "reset_all_accounts",
        lambda: mongo_reset_called.append(True) or {"users": 2, "vendors": 1, "buyers": 0, "counters": 2},
    )

    reset_res = db_pipeline.reset_all_users(yes=True, flask_app=app)
    assert mongo_reset_called == [True]
    assert reset_res["sql_deleted"]["users"] == 1
    assert reset_res["sql_deleted"]["vendors"] == 1

    with app.app_context():
        assert User.query.count() == 0
        assert Vendor.query.count() == 0
        assert Buyer.query.count() == 0
        assert Product.query.count() == 1
        assert KnowledgeChunk.query.count() == 1


def test_sql_statement_splitter_and_sql_file_migrations_and_scripts(app, tmp_path):
    script = """
    -- Comment with semicolon ; inside it
    /* Block comment ; with semicolons */
    SELECT 'a;b' AS literal_semi;
    INSERT INTO demo VALUES ('it''s;fine');
    -- Trailing comment only;
    """
    stmts = migrations.split_sql_statements(script)
    assert len(stmts) == 2
    assert "literal_semi" in stmts[0]
    assert "it''s;fine" in stmts[1]

    # Versioned .sql migrations execute once and are tracked in schema_migrations
    mig_dir = tmp_path / "sql_migrations"
    mig_dir.mkdir()
    (mig_dir / "012_create_pipeline_audit.sql").write_text(
        "-- Sample SQL migration\n"
        "CREATE TABLE IF NOT EXISTS pipeline_audit (id INTEGER PRIMARY KEY, note TEXT NOT NULL);\n"
        "INSERT INTO pipeline_audit (id, note) VALUES (1, 'bootstrapped');\n",
        encoding="utf-8",
    )

    first = db_pipeline.run_db_migrations(app, sql_migrations_dir=str(mig_dir))
    assert "012_create_pipeline_audit" in first["applied_sql_migrations"]
    second = db_pipeline.run_db_migrations(app, sql_migrations_dir=str(mig_dir))
    assert second["applied_sql_migrations"] == []

    with app.app_context():
        rows = db.session.execute(text("SELECT note FROM pipeline_audit")).fetchall()
        assert [r[0] for r in rows] == ["bootstrapped"]
        _seed_sample_state()

    # Built-in read-only .sql scripts run WITHOUT --yes
    counts_res = db_pipeline.run_sql_script_file("sql/scripts/inspect_counts.sql", flask_app=app)
    assert counts_res["statements_executed"] == 1
    count_map = {r["table_name"]: r["row_count"] for r in counts_res["results"][0]["rows"]}
    assert count_map["users"] == 3
    assert count_map["products"] == 1

    users_res = db_pipeline.run_sql_script_file("sql/scripts/list_users.sql", flask_app=app)
    assert users_res["results"][0]["row_count"] == 3

    # Write/DELETE .sql script is blocked without --yes and succeeds with yes=True
    with pytest.raises(ValueError, match="write or DDL"):
        db_pipeline.run_sql_script_file("sql/scripts/clear_user_data.sql", yes=False, flask_app=app)
    assert db_pipeline.main(["run-sql", "--file", "sql/scripts/clear_user_data.sql"]) == 2

    clear_res = db_pipeline.run_sql_script_file(
        "sql/scripts/clear_user_data.sql", yes=True, flask_app=app
    )
    assert clear_res["statements_executed"] == 15

    after_counts = db_pipeline.run_sql_script_file("sql/scripts/inspect_counts.sql", flask_app=app)
    after_map = {r["table_name"]: r["row_count"] for r in after_counts["results"][0]["rows"]}
    assert after_map["users"] == 0
    assert after_map["orders"] == 0
    assert after_map["products"] == 1


def test_migration_012_rebuilds_legacy_sqlite_inline_unique_phone(tmp_path):
    """Verify legacy SQLite inline UNIQUE(phone) (sqlite_autoindex) is replaced cleanly while keeping FK rows."""
    import sqlite3
    from flask import Flask

    db_file = tmp_path / "legacy_users.db"
    conn = sqlite3.connect(db_file)
    conn.executescript(
        "PRAGMA foreign_keys=ON;\n"
        "CREATE TABLE users ("
        "id INTEGER NOT NULL PRIMARY KEY, "
        "name VARCHAR(120) NOT NULL, "
        "phone VARCHAR(20) NOT NULL UNIQUE, "
        "password_hash VARCHAR(255) NOT NULL, "
        "role VARCHAR(20) NOT NULL, "
        "created_at DATETIME);\n"
        "CREATE TABLE vendors ("
        "id INTEGER NOT NULL PRIMARY KEY, "
        "user_id INTEGER UNIQUE REFERENCES users(id), "
        "name VARCHAR(120) NOT NULL, "
        "phone VARCHAR(20) NOT NULL UNIQUE);\n"
        "INSERT INTO users (id, name, phone, password_hash, role) VALUES (1, 'V1', '9999999999', 'h', 'vendor');\n"
        "INSERT INTO vendors (id, user_id, name, phone) VALUES (1, 1, 'V1 Stall', '9999999999');\n"
    )
    conn.commit()
    conn.close()

    mig_app = Flask("mig_test")
    mig_app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_file}"
    mig_app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    db.init_app(mig_app)

    res = db_pipeline.run_db_migrations(mig_app)
    assert "011_user_phone_role_unique" in res["applied_sql_migrations"]
    assert "012_fix_sqlite_users_phone_role_unique" in res["applied_sql_migrations"]

    with mig_app.app_context():
        db.engine.dispose()

    # Same phone can now be inserted with role='customer' in SQLite
    check_conn = sqlite3.connect(db_file)
    check_conn.execute("PRAGMA foreign_keys=ON")
    check_conn.execute(
        "INSERT INTO users (id, name, phone, password_hash, role) VALUES (2, 'C1', '9999999999', 'h2', 'customer')"
    )
    rows = check_conn.execute("SELECT id, role FROM users ORDER BY id").fetchall()
    check_conn.close()
    assert rows == [(1, "vendor"), (2, "customer")]


def test_seed_chennai_vendors_sql_script_is_idempotent(app):
    db_pipeline.run_db_migrations(app)

    # Write SQL script must refuse execution without yes=True
    with pytest.raises(ValueError, match="write or DDL"):
        db_pipeline.run_sql_script_file(
            "sql/scripts/seed_chennai_vendors.sql", yes=False, flask_app=app
        )

    first = db_pipeline.run_sql_script_file(
        "sql/scripts/seed_chennai_vendors.sql", yes=True, flask_app=app
    )
    assert first["statements_executed"] > 10

    with app.app_context():
        assert Vendor.query.count() == 4
        assert User.query.count() == 4
        assert Product.query.count() == 35
        assert VendorProduct.query.count() == 41
        assert DailyStock.query.count() == 41

    # Running the SQL script a second time must not duplicate any rows
    db_pipeline.run_sql_script_file(
        "sql/scripts/seed_chennai_vendors.sql", yes=True, flask_app=app
    )
    with app.app_context():
        assert Vendor.query.count() == 4
        assert VendorProduct.query.count() == 41
        assert DailyStock.query.count() == 41



