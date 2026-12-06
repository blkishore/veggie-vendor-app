from datetime import date, timedelta


def login(client, phone, password):
    resp = client.post(
        "/api/auth/login",
        json={"phone": phone, "password": password},
    )
    assert resp.status_code == 200
    token = resp.get_json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_health(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "ok"


def test_public_legal_and_data_deletion_pages(client, monkeypatch):
    import base64
    import hashlib
    import hmac
    import json

    for path in ("/data-deletion", "/api/data-deletion", "/data-deletion?confirmation=vvdel_123"):
        r = client.get(path)
        assert r.status_code == 200
        assert "Data Deletion Instructions" in r.get_data(as_text=True)

    for path in ("/privacy-policy", "/api/privacy-policy"):
        r = client.get(path)
        assert r.status_code == 200
        assert "Privacy Policy" in r.get_data(as_text=True)

    # Meta data deletion callback GET probe & signed_request POST verification
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "meta-test-secret")
    assert client.get("/data-deletion-callback").status_code == 200
    assert client.post("/api/meta/data-deletion", data={"signed_request": "bad.sig"}).status_code == 400

    payload_b64 = base64.urlsafe_b64encode(
        json.dumps({"user_id": "99887766", "algorithm": "HMAC-SHA256"}).encode("utf-8")
    ).rstrip(b"=").decode("ascii")
    sig_b64 = base64.urlsafe_b64encode(
        hmac.new(b"meta-test-secret", payload_b64.encode("ascii"), hashlib.sha256).digest()
    ).rstrip(b"=").decode("ascii")

    cb = client.post(
        "/data-deletion-callback",
        data={"signed_request": f"{sig_b64}.{payload_b64}"},
    )
    assert cb.status_code == 200
    cb_json = cb.get_json()
    assert cb_json["confirmation_code"].startswith("vvdel_")
    assert f"confirmation={cb_json['confirmation_code']}" in cb_json["url"]

    confirm_page = client.get(f"/data-deletion?confirmation={cb_json['confirmation_code']}")
    assert confirm_page.status_code == 200
    assert cb_json["confirmation_code"] in confirm_page.get_data(as_text=True)


def test_list_products_empty(client):
    resp = client.get("/api/products")
    assert resp.status_code == 200
    assert resp.get_json() == []


def test_add_stock_entry_and_summary(client, seeded):
    today = date.today().isoformat()
    headers = login(client, "9000000000", "vendorpass")

    resp = client.post(
        "/api/stock",
        headers=headers,
        json={
            "vendor_id": seeded["vendor_id"],
            "product_id": seeded["product_id"],
            "stock_date": today,
            "purchased_qty": 10,
            "unit_cost": 20,
            "sold_qty": 7,
            "unit_price": 30,
        },
    )
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["cost_total"] == 200
    assert body["revenue_total"] == 210
    assert body["profit"] == 10

    summary = client.get(
        f"/api/vendors/{seeded['vendor_id']}/summary?date={today}",
        headers=headers,
    ).get_json()
    assert summary["total_profit"] == 10
    assert len(summary["items"]) == 1


def test_stock_entry_missing_required_fields(client, seeded):
    headers = login(client, "9000000000", "vendorpass")
    resp = client.post("/api/stock", headers=headers, json={"vendor_id": 1})
    assert resp.status_code == 400
    assert "error" in resp.get_json()


def test_buyer_demand_submission_appears_in_vendor_view(client, seeded):
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    buyer_headers = login(client, "9000000001", "buyerpass")
    vendor_headers = login(client, "9000000000", "vendorpass")

    resp = client.post(
        "/api/demand",
        headers=buyer_headers,
        json={
            "buyer_id": seeded["buyer_id"],
            "vendor_id": seeded["vendor_id"],
            "product_id": seeded["product_id"],
            "quantity": 2.5,
            "requested_for_date": tomorrow,
        },
    )
    assert resp.status_code == 201
    assert resp.get_json()["status"] == "pending"

    vendor_view = client.get(
        f"/api/vendors/{seeded['vendor_id']}/demand?date={tomorrow}",
        headers=vendor_headers,
    ).get_json()
    assert len(vendor_view) == 1
    assert vendor_view[0]["quantity"] == 2.5
    assert vendor_view[0]["product"] == "Tomato"


def test_procurement_list_blends_preorders_and_prediction(client, seeded):
    """The core business logic: recommended_purchase_qty should equal
    pre-ordered quantity plus the AI-predicted walk-in quantity."""
    tomorrow = (date.today() + timedelta(days=1)).isoformat()

    buyer_headers = login(client, "9000000001", "buyerpass")
    vendor_headers = login(client, "9000000000", "vendorpass")

    client.post(
        "/api/demand",
        headers=buyer_headers,
        json={
            "buyer_id": seeded["buyer_id"],
            "vendor_id": seeded["vendor_id"],
            "product_id": seeded["product_id"],
            "quantity": 3,
            "requested_for_date": tomorrow,
        },
    )

    result = client.get(
        f"/api/vendors/{seeded['vendor_id']}/procurement-list?date={tomorrow}",
        headers=vendor_headers,
    ).get_json()

    tomato_row = next(
        row for row in result["procurement_list"] if row["product"] == "Tomato"
    )
    assert tomato_row["pre_ordered_qty"] == 3
    assert tomato_row["predicted_walkin_qty"] > 0
    expected_total = round(
        tomato_row["pre_ordered_qty"] + tomato_row["predicted_walkin_qty"], 2
    )
    assert tomato_row["recommended_purchase_qty"] == expected_total


def test_confirm_demand_with_token_payment(client, seeded):
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    buyer_headers = login(client, "9000000001", "buyerpass")
    vendor_headers = login(client, "9000000000", "vendorpass")

    created = client.post(
        "/api/demand",
        headers=buyer_headers,
        json={
            "buyer_id": seeded["buyer_id"],
            "vendor_id": seeded["vendor_id"],
            "product_id": seeded["product_id"],
            "quantity": 1,
            "requested_for_date": tomorrow,
        },
    ).get_json()

    resp = client.patch(
        f"/api/demand/{created['id']}/confirm",
        headers=vendor_headers,
        json={"token_paid": True},
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["status"] == "confirmed"
    assert body["payment_status"] == "token_paid"


def test_list_vendors_and_buyers(client, seeded, monkeypatch):
    import mongo_store
    from models import Vendor, db

    # Add a second SQL vendor to verify /api/vendors merges SQL + MongoDB without dropping SQL rows
    extra_vendor = Vendor(name="Koyambedu Sample Stall", phone="9840999999", available=True)
    db.session.add(extra_vendor)
    db.session.commit()

    resp = client.get("/api/vendors")
    assert resp.status_code == 200
    assert "no-store" in resp.headers.get("Cache-Control", "")
    vendors = resp.get_json()
    assert isinstance(vendors, list)
    assert any(v["id"] == seeded["vendor_id"] for v in vendors)
    assert any(v["id"] == extra_vendor.id for v in vendors)

    # Simulate MongoDB returning only 1 vendor while SQL holds additional SQL-seeded vendors
    monkeypatch.setattr(mongo_store, "is_enabled", lambda: True)
    monkeypatch.setattr(
        mongo_store,
        "list_vendors",
        lambda: [{
            "id": seeded["vendor_id"],
            "name": "Seeded Vendor Only",
            "phone": "9000000000",
            "available": True,
            "is_mobile": False,
        }],
    )
    merged_resp = client.get("/api/vendors")
    assert merged_resp.status_code == 200
    merged_vendors = merged_resp.get_json()
    assert {v["id"] for v in merged_vendors} >= {seeded["vendor_id"], extra_vendor.id}
    monkeypatch.undo()

    vendor_headers = login(client, "9000000000", "vendorpass")
    resp = client.get("/api/buyers", headers=vendor_headers)
    assert resp.status_code == 200
    buyers = resp.get_json()
    assert isinstance(buyers, list)
    assert any(b["id"] == seeded["buyer_id"] for b in buyers)


def test_vendor_not_found_returns_404(client):
    resp = client.get("/api/vendors/999")
    assert resp.status_code == 404


def test_register_login_and_auth_me(client, seeded):
    reg_vendor = client.post(
        "/api/auth/register",
        json={
            "name": "Meena",
            "store_name": "Meena Fresh Stall",
            "phone": "9888888881",
            "password": "secret123",
            "role": "vendor",
        },
    )
    assert reg_vendor.status_code == 201
    v_body = reg_vendor.get_json()
    assert v_body["profile"]["name"] == "Meena Fresh Stall"
    assert v_body["user"]["name"] == "Meena"

    dup = client.post(
        "/api/auth/register",
        json={
            "name": "Meena",
            "phone": "9888888881",
            "password": "secret123",
            "role": "vendor",
        },
    )
    assert dup.status_code == 400

    empty_pw = client.post(
        "/api/auth/register",
        json={
            "name": "Test",
            "phone": "9888888882",
            "password": "",
            "role": "customer",
        },
    )
    assert empty_pw.status_code == 400

    me_unauth = client.get("/api/auth/me")
    assert me_unauth.status_code == 401

    me_auth = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {v_body['token']}"},
    )
    assert me_auth.status_code == 200
    assert me_auth.get_json()["profile"]["id"] == v_body["profile"]["id"]


def test_cross_vendor_isolation_and_bad_dates(client, seeded):
    other = client.post(
        "/api/auth/register",
        json={
            "name": "Other Vendor",
            "phone": "9777777777",
            "password": "secret123",
            "role": "vendor",
        },
    )
    assert other.status_code == 201
    other_headers = {"Authorization": f"Bearer {other.get_json()['token']}"}

    assert client.get(
        f"/api/vendors/{seeded['vendor_id']}/summary", headers=other_headers
    ).status_code == 403
    assert client.get(
        f"/api/vendors/{seeded['vendor_id']}/demand", headers=other_headers
    ).status_code == 403
    assert client.patch(
        f"/api/vendors/{seeded['vendor_id']}",
        headers=other_headers,
        json={"available": False},
    ).status_code == 403

    owner_headers = login(client, "9000000000", "vendorpass")
    for path in (
        f"/api/vendors/{seeded['vendor_id']}/demand?date=not-a-date",
        f"/api/vendors/{seeded['vendor_id']}/procurement-list?date=not-a-date",
        f"/api/vendors/{seeded['vendor_id']}/summary?date=not-a-date",
    ):
        assert client.get(path, headers=owner_headers).status_code == 400


def test_vendor_settings_update_and_nearby(client, seeded):
    vendor_headers = login(client, "9000000000", "vendorpass")

    bad_hours = client.patch(
        f"/api/vendors/{seeded['vendor_id']}",
        headers=vendor_headers,
        json={"opening_hours": "9am-9pm"},
    )
    assert bad_hours.status_code == 400

    updated = client.patch(
        f"/api/vendors/{seeded['vendor_id']}",
        headers=vendor_headers,
        json={
            "name": "Updated Stall",
            "available": True,
            "is_mobile": True,
            "opening_hours": "07:00-21:00",
            "location_lat": 13.0827,
            "location_lng": 80.2707,
        },
    )
    assert updated.status_code == 200
    assert updated.get_json()["name"] == "Updated Stall"
    assert updated.get_json()["is_mobile"] is True

    nearby = client.get("/api/vendors/nearby?lat=13.0827&lng=80.2707&radius_km=5")
    assert nearby.status_code == 200
    results = nearby.get_json()
    assert len(results) == 1
    assert results[0]["distance_km"] == 0.0


def test_catalog_orders_stock_deduction_and_transactions(client, seeded):
    vendor_headers = login(client, "9000000000", "vendorpass")
    buyer_headers = login(client, "9000000001", "buyerpass")

    bad_catalog = client.post(
        f"/api/vendors/{seeded['vendor_id']}/catalog",
        headers=vendor_headers,
        json={"product_id": 9999, "price": 40},
    )
    assert bad_catalog.status_code == 400

    saved = client.post(
        f"/api/vendors/{seeded['vendor_id']}/catalog",
        headers=vendor_headers,
        json={"product_id": seeded["product_id"], "price": 40, "stock": 5, "available": True},
    )
    assert saved.status_code == 201

    oversell = client.post(
        "/api/orders",
        headers=buyer_headers,
        json={
            "vendor_id": seeded["vendor_id"],
            "mode": "pickup",
            "items": [{"product_id": seeded["product_id"], "quantity": 6}],
        },
    )
    assert oversell.status_code == 400
    assert oversell.get_json()["error"] == "insufficient_stock"

    order1 = client.post(
        "/api/orders",
        headers=buyer_headers,
        json={
            "vendor_id": seeded["vendor_id"],
            "mode": "delivery",
            "items": [{"product_id": seeded["product_id"], "quantity": 2}],
        },
    )
    assert order1.status_code == 201
    o1 = order1.get_json()
    assert o1["total_amount"] == 80.0
    assert o1["buyer_name"] == "Test Buyer"

    # Stock should have decremented from 5 to 3
    catalog = client.get(f"/api/vendors/{seeded['vendor_id']}/catalog").get_json()
    assert catalog[0]["stock"] == 3.0

    # Vendor accepts then fulfills order1
    assert client.patch(
        f"/api/orders/{o1['id']}/status",
        headers=vendor_headers,
        json={"status": "accepted"},
    ).status_code == 200
    assert client.patch(
        f"/api/orders/{o1['id']}/status",
        headers=vendor_headers,
        json={"status": "fulfilled"},
    ).status_code == 200

    # Buyer cannot cancel an already fulfilled order
    assert client.patch(
        f"/api/orders/{o1['id']}/status",
        headers=buyer_headers,
        json={"status": "cancelled"},
    ).status_code == 400

    # Buyer can view their orders and cancel a pending order
    order2 = client.post(
        "/api/orders",
        headers=buyer_headers,
        json={
            "vendor_id": seeded["vendor_id"],
            "mode": "pickup",
            "items": [{"product_id": seeded["product_id"], "quantity": 1}],
        },
    ).get_json()
    assert client.patch(
        f"/api/orders/{order2['id']}/status",
        headers=buyer_headers,
        json={"status": "cancelled"},
    ).status_code == 200
    my_orders = client.get("/api/orders", headers=buyer_headers).get_json()
    assert len(my_orders) == 2

    # Transactions record & list
    bad_txn = client.post(
        "/api/transactions",
        headers=vendor_headers,
        json={"vendor_id": seeded["vendor_id"], "buyer_id": 9999, "amount": 80, "mode": "upi"},
    )
    assert bad_txn.status_code == 400

    good_txn = client.post(
        "/api/transactions",
        headers=vendor_headers,
        json={"vendor_id": seeded["vendor_id"], "buyer_id": seeded["buyer_id"], "amount": 80, "mode": "upi"},
    )
    assert good_txn.status_code == 201
    txns = client.get(
        f"/api/vendors/{seeded['vendor_id']}/transactions", headers=vendor_headers
    ).get_json()
    assert len(txns) == 1
    assert txns[0]["amount"] == 80.0


def test_fulfill_order_syncs_daily_stock_copy_previous_and_qr(client, seeded):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    vendor_headers = login(client, "9000000000", "vendorpass")
    buyer_headers = login(client, "9000000001", "buyerpass")

    # QR code endpoint returns valid SVG linking to vendor
    qr_resp = client.get(f"/api/vendors/{seeded['vendor_id']}/qr.svg?base_url=https://veggie.local")
    assert qr_resp.status_code == 200
    assert qr_resp.mimetype == "image/svg+xml"
    assert b"<svg" in qr_resp.data

    # Copy previous day's stock into today
    today_ist = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
    copy_resp = client.post(
        f"/api/vendors/{seeded['vendor_id']}/stock/copy-previous",
        headers=vendor_headers,
        json={"target_date": today_ist},
    )
    assert copy_resp.status_code == 201
    assert copy_resp.get_json()["copied"] == 1

    # Add catalog item and place + fulfill an order with payment_mode="upi"
    client.post(
        f"/api/vendors/{seeded['vendor_id']}/catalog",
        headers=vendor_headers,
        json={"product_id": seeded["product_id"], "price": 35, "stock": 10, "available": True},
    )
    order = client.post(
        "/api/orders",
        headers=buyer_headers,
        json={
            "vendor_id": seeded["vendor_id"],
            "mode": "pickup",
            "items": [{"product_id": seeded["product_id"], "quantity": 2}],
        },
    ).get_json()

    client.patch(
        f"/api/orders/{order['id']}/status",
        headers=vendor_headers,
        json={"status": "accepted"},
    )
    fulfilled = client.patch(
        f"/api/orders/{order['id']}/status",
        headers=vendor_headers,
        json={"status": "fulfilled", "payment_mode": "upi"},
    )
    assert fulfilled.status_code == 200

    # DailyStock sold_qty should now reflect the fulfilled 2 units
    stock_rows = client.get(
        f"/api/vendors/{seeded['vendor_id']}/stock?date={today_ist}",
        headers=vendor_headers,
    ).get_json()
    assert len(stock_rows) == 1
    assert stock_rows[0]["sold_qty"] == 2.0

    # Transaction should have been auto-recorded for 70.0 INR
    txns = client.get(
        f"/api/vendors/{seeded['vendor_id']}/transactions", headers=vendor_headers
    ).get_json()
    assert len(txns) == 1
    assert txns[0]["amount"] == 70.0
    assert txns[0]["mode"] == "upi"


def test_preorder_not_double_counted_and_vendor_upi_id(client, seeded):
    vendor_headers = login(client, "9000000000", "vendorpass")
    buyer_headers = login(client, "9000000001", "buyerpass")

    # Vendor UPI validation & update
    assert client.patch(
        f"/api/vendors/{seeded['vendor_id']}",
        headers=vendor_headers,
        json={"upi_id": "invalid-upi"},
    ).status_code == 400
    upi_ok = client.patch(
        f"/api/vendors/{seeded['vendor_id']}",
        headers=vendor_headers,
        json={"upi_id": "teststall@upi"},
    )
    assert upi_ok.status_code == 200
    assert upi_ok.get_json()["upi_id"] == "teststall@upi"

    # Historical pre-order on yesterday's date (sold_qty=8, pre_ordered=3 => walkin=5)
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    client.post(
        "/api/demand",
        headers=buyer_headers,
        json={
            "vendor_id": seeded["vendor_id"],
            "product_id": seeded["product_id"],
            "quantity": 3,
            "requested_for_date": yesterday,
        },
    )

    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    client.post(
        "/api/demand",
        headers=buyer_headers,
        json={
            "vendor_id": seeded["vendor_id"],
            "product_id": seeded["product_id"],
            "quantity": 4,
            "requested_for_date": tomorrow,
        },
    )

    proc = client.get(
        f"/api/vendors/{seeded['vendor_id']}/procurement-list?date={tomorrow}",
        headers=vendor_headers,
    ).get_json()
    row = next(r for r in proc["procurement_list"] if r["product"] == "Tomato")
    # Walk-in should reflect subtraction of yesterday's 3-unit pre-order (< 8.0)
    assert row["predicted_walkin_qty"] < 8.0
    assert row["pre_ordered_qty"] == 4.0
    assert row["wastage_risk"] == "medium"  # 2/10 = 20% unsold ratio
    assert row["recommended_min"] <= row["recommended_purchase_qty"] <= row["recommended_max"]


def test_migrations_photos_and_pagination(client, app, seeded, tmp_path):
    import io
    from sqlalchemy import create_engine, text
    from migrations import run_migrations

    vendor_headers = login(client, "9000000000", "vendorpass")
    buyer_headers = login(client, "9000000001", "buyerpass")

    # 1. File upload + URL photo + list + delete
    bad_ext = client.post(
        f"/api/vendors/{seeded['vendor_id']}/photos",
        headers=vendor_headers,
        data={"file": (io.BytesIO(b"hello"), "notes.txt")},
        content_type="multipart/form-data",
    )
    assert bad_ext.status_code == 400

    uploaded = client.post(
        f"/api/vendors/{seeded['vendor_id']}/photos",
        headers=vendor_headers,
        data={
            "caption": "Morning tomatoes",
            "file": (io.BytesIO(b"\xff\xd8\xff\xe0dummyjpeg"), "tomatoes.jpg"),
        },
        content_type="multipart/form-data",
    )
    assert uploaded.status_code == 201
    photo = uploaded.get_json()
    assert photo["url"].startswith("/api/uploads/")

    # Uploaded file is served cleanly
    served = client.get(photo["url"])
    assert served.status_code == 200
    served.close()

    url_added = client.post(
        f"/api/vendors/{seeded['vendor_id']}/photos",
        headers=vendor_headers,
        json={"url": "https://example.com/fresh.jpg", "caption": "Stall view"},
    )
    assert url_added.status_code == 201

    photos = client.get(f"/api/vendors/{seeded['vendor_id']}/photos").get_json()
    assert len(photos) == 2

    deleted = client.delete(
        f"/api/vendors/{seeded['vendor_id']}/photos/{photo['id']}",
        headers=vendor_headers,
    )
    assert deleted.status_code == 200
    assert len(client.get(f"/api/vendors/{seeded['vendor_id']}/photos").get_json()) == 1

    # 2. Optional pagination on orders & transactions
    client.post(
        f"/api/vendors/{seeded['vendor_id']}/catalog",
        headers=vendor_headers,
        json={"product_id": seeded["product_id"], "price": 25, "stock": 50, "available": True},
    )
    for _ in range(3):
        client.post(
            "/api/orders",
            headers=buyer_headers,
            json={
                "vendor_id": seeded["vendor_id"],
                "mode": "pickup",
                "items": [{"product_id": seeded["product_id"], "quantity": 1}],
            },
        )
    paged = client.get(
        f"/api/vendors/{seeded['vendor_id']}/orders?page=1&per_page=2",
        headers=vendor_headers,
    ).get_json()
    assert paged["total"] == 3
    assert paged["pages"] == 2
    assert len(paged["items"]) == 2

    # 3. Migration runner adds missing upi_id column on a legacy SQLite DB
    from flask import Flask
    from models import db as test_db
    from sqlalchemy import inspect as sa_inspect

    legacy_db = tmp_path / "legacy.db"
    engine = create_engine(f"sqlite:///{legacy_db}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE vendors (id INTEGER PRIMARY KEY, name VARCHAR(120), phone VARCHAR(20))"))
    engine.dispose()

    mig_app = Flask("migration_test")
    mig_app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{legacy_db}"
    mig_app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    test_db.init_app(mig_app)

    applied = run_migrations(mig_app)
    assert "001_vendor_upi_id" in applied
    with mig_app.app_context():
        cols = {c["name"] for c in sa_inspect(test_db.engine).get_columns("vendors")}
        assert "upi_id" in cols
    # Running again is idempotent
    assert run_migrations(mig_app) == []


def test_ml_forecaster_and_vendor_assistant(client, app, seeded):
    from models import db, DailyStock

    vendor_headers = login(client, "9000000000", "vendorpass")

    # Seeded has 14 days -> uses heuristic
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    proc_small = client.get(
        f"/api/vendors/{seeded['vendor_id']}/procurement-list?date={tomorrow}",
        headers=vendor_headers,
    ).get_json()
    assert proc_small["procurement_list"][0]["model_type"] == "heuristic"

    # Add 10 more historical days (total 24 >= 21) -> activates ML Ridge model
    with app.app_context():
        today = date.today()
        for days_ago in range(24, 14, -1):
            db.session.add(
                DailyStock(
                    vendor_id=seeded["vendor_id"],
                    product_id=seeded["product_id"],
                    stock_date=today - timedelta(days=days_ago),
                    purchased_qty=12,
                    unit_cost=20,
                    sold_qty=9,
                    unit_price=30,
                )
            )
        db.session.commit()

    proc_ml = client.get(
        f"/api/vendors/{seeded['vendor_id']}/procurement-list?date={tomorrow}",
        headers=vendor_headers,
    ).get_json()
    tomato_ml = proc_ml["procurement_list"][0]
    assert tomato_ml["model_type"] == "ml_ridge"
    assert tomato_ml["predicted_walkin_qty"] > 0

    # Assistant endpoint validation & tool responses
    assert client.post(
        f"/api/vendors/{seeded['vendor_id']}/assistant",
        headers=vendor_headers,
        json={"question": ""},
    ).status_code == 400

    reply = client.post(
        f"/api/vendors/{seeded['vendor_id']}/assistant",
        headers=vendor_headers,
        json={"question": "What had the most wastage this week and what should I buy tomorrow?"},
    )
    assert reply.status_code == 200
    body = reply.get_json()
    assert "get_wastage_report" in body["tools_used"]
    assert "get_procurement_list" in body["tools_used"]
    assert "Tomato" in body["answer"]


def test_custom_product_creation_image_upload_and_payment_qr(client, seeded):
    import io

    vendor_headers = login(client, "9000000000", "vendorpass")

    # 1. Create custom product -> auto-populates Tamil & Hindi translations
    prod_resp = client.post(
        "/api/products",
        headers=vendor_headers,
        json={"name": "Ladies Finger", "unit": "kg"},
    )
    assert prod_resp.status_code == 201
    prod = prod_resp.get_json()
    assert prod["name"] == "Ladies Finger"
    assert prod["name_ta"] == "வெண்டைக்காய்"
    assert prod["name_hi"] == "भिंडी"

    # Case-insensitive duplicate returns existing product (200)
    dup_resp = client.post(
        "/api/products",
        headers=vendor_headers,
        json={"name": "ladies finger", "unit": "kg"},
    )
    assert dup_resp.status_code == 200
    assert dup_resp.get_json()["id"] == prod["id"]

    # 2. Upsert vendor catalog listing with product image file attached directly
    listing_resp = client.post(
        f"/api/vendors/{seeded['vendor_id']}/catalog",
        headers=vendor_headers,
        data={
            "product_id": str(prod["id"]),
            "price": "45.5",
            "stock": "12",
            "available": "true",
            "file": (io.BytesIO(b"\xff\xd8\xff\xe0dummyjpeg"), "okra.jpg"),
        },
        content_type="multipart/form-data",
    )
    assert listing_resp.status_code == 201
    listing = listing_resp.get_json()
    assert listing["image_url"].startswith("/api/uploads/")
    assert listing["product_name"] == "Ladies Finger"

    # 3. Upload and delete vendor payment QR image
    qr_resp = client.post(
        f"/api/vendors/{seeded['vendor_id']}/payment-qr",
        headers=vendor_headers,
        data={"file": (io.BytesIO(b"\x89PNG\r\n\x1a\ndummypng"), "payqr.png")},
        content_type="multipart/form-data",
    )
    assert qr_resp.status_code == 201
    assert qr_resp.get_json()["payment_qr_url"].startswith("/api/uploads/")

    del_qr = client.delete(
        f"/api/vendors/{seeded['vendor_id']}/payment-qr",
        headers=vendor_headers,
    )
    assert del_qr.status_code == 200
    assert del_qr.get_json()["payment_qr_url"] is None


def test_tanglish_resolution_and_vendor_customer_chat_flows(client, seeded):
    vendor_headers = login(client, "9000000000", "vendorpass")
    buyer_headers = login(client, "9000000001", "buyerpass")

    # 1. Typing 'thakkali' resolves to existing 'Tomato' and enriches Tamil/Hindi fields
    thakkali_resp = client.post(
        "/api/products",
        headers=vendor_headers,
        json={"name": "thakkali", "unit": "kg"},
    )
    assert thakkali_resp.status_code == 200
    thakkali_data = thakkali_resp.get_json()
    assert thakkali_data["id"] == seeded["product_id"]
    assert thakkali_data["name"] == "Tomato"
    assert thakkali_data["name_ta"] == "தக்காளி"
    assert thakkali_data["name_hi"] == "टमाटर"

    # 2. Vendor Chat-to-Catalog preview & apply (Tanglish + English mix)
    preview = client.post(
        f"/api/vendors/{seeded['vendor_id']}/chat-catalog",
        headers=vendor_headers,
        json={
            "message": "thakkali 40 rs 20kg, vendakkai 50 rs 10kg, kovakkai 60 rs 5kg",
            "apply": False,
        },
    )
    assert preview.status_code == 200
    p_items = preview.get_json()["items"]
    assert len(p_items) == 3
    assert [it["name"] for it in p_items] == ["Tomato", "Ladies Finger", "Ivy Gourd"]
    assert p_items[1]["name_ta"] == "வெண்டைக்காய்"
    assert p_items[2]["name_ta"] == "கோவக்காய்"

    applied = client.post(
        f"/api/vendors/{seeded['vendor_id']}/chat-catalog",
        headers=vendor_headers,
        json={"items": p_items, "apply": True},
    )
    assert applied.status_code == 201
    assert applied.get_json()["applied_count"] == 3

    # Verify newly created products now show up in GET /api/products dropdown
    all_prods = client.get("/api/products").get_json()
    names = {p["name"] for p in all_prods}
    assert {"Tomato", "Ladies Finger", "Ivy Gourd"} <= names

    # 3. Customer Chat-to-Order against vendor's catalog
    chat_order = client.post(
        "/api/customer/chat-order",
        headers=buyer_headers,
        json={
            "vendor_id": seeded["vendor_id"],
            "message": "thakkali 2kg, vendakkai 500g, murungaikkai 1kg",
        },
    )
    assert chat_order.status_code == 200
    co_body = chat_order.get_json()
    assert co_body["intent"] == "order"
    matched = co_body["matched_items"]
    assert len(matched) == 3
    assert matched[0]["product_name"] == "Tomato"
    assert matched[0]["available_now"] is True
    assert matched[0]["price"] == 40.0
    assert matched[0]["quantity"] == 2.0
    assert matched[1]["product_name"] == "Ladies Finger"
    assert matched[1]["available_now"] is True
    assert matched[1]["quantity"] == 0.5
    assert matched[2]["product_name"] == "Drumstick"
    assert matched[2]["available_now"] is False

    # 4. Pre-order intent detection ('nalakku' = tomorrow)
    chat_preorder = client.post(
        "/api/customer/chat-order",
        headers=buyer_headers,
        json={"vendor_id": seeded["vendor_id"], "message": "nalakku thakkali 3kg"},
    )
    assert chat_preorder.status_code == 200
    assert chat_preorder.get_json()["intent"] == "preorder"


def test_voice_transcribe_endpoint_and_fallback(client, seeded, monkeypatch):
    import io
    import app as app_module

    # Unauthenticated request rejected
    unauth = client.post("/api/voice/transcribe")
    assert unauth.status_code == 401

    vendor_headers = login(client, "9000000000", "vendorpass")

    # When GROQ_API_KEY is unset, returns 503 voice_unavailable so client falls back
    monkeypatch.setattr(app_module, "is_groq_whisper_enabled", lambda: False)
    unavailable = client.post(
        "/api/voice/transcribe",
        headers=vendor_headers,
        data={"audio": (io.BytesIO(b"RIFF....WAVEfmt "), "clip.webm")},
        content_type="multipart/form-data",
    )
    assert unavailable.status_code == 503
    assert unavailable.get_json()["error"] == "voice_unavailable"

    # When enabled, missing audio returns 400 and valid audio uses Whisper helper
    monkeypatch.setattr(app_module, "is_groq_whisper_enabled", lambda: True)
    no_file = client.post("/api/voice/transcribe", headers=vendor_headers)
    assert no_file.status_code == 400

    monkeypatch.setattr(
        app_module,
        "transcribe_audio_bytes",
        lambda audio_bytes, filename="audio.webm", content_type="audio/webm", lang=None: {
            "text": "thakkali 2kg",
            "model": "whisper-large-v3-turbo",
            "language": lang or "auto",
        },
    )
    ok = client.post(
        "/api/voice/transcribe",
        headers=vendor_headers,
        data={"audio": (io.BytesIO(b"\x1a\x45\xdf\xa3fake-audio-bytes"), "voice.webm"), "lang": "ta"},
        content_type="multipart/form-data",
    )
    assert ok.status_code == 200
    assert ok.get_json()["text"] == "thakkali 2kg"
    assert ok.get_json()["language"] == "ta"


def test_chat_intent_actions_pause_resume_remove_cancel(client, seeded):
    vendor_headers = login(client, "9000000000", "vendorpass")
    buyer_headers = login(client, "9000000001", "buyerpass")

    # Seed Tomato into vendor catalog via chat-catalog
    seed_res = client.post(
        f"/api/vendors/{seeded['vendor_id']}/chat-catalog",
        headers=vendor_headers,
        json={"message": "thakkali 40 rs 10kg", "apply": True},
    )
    assert seed_res.status_code == 201

    # Pause tomato via chat
    pause_preview = client.post(
        f"/api/vendors/{seeded['vendor_id']}/chat-catalog",
        headers=vendor_headers,
        json={"message": "pause thakkali", "apply": False},
    )
    assert pause_preview.status_code == 200
    pause_items = pause_preview.get_json()["items"]
    assert pause_items[0]["action"] == "pause"

    pause_apply = client.post(
        f"/api/vendors/{seeded['vendor_id']}/chat-catalog",
        headers=vendor_headers,
        json={"items": pause_items, "apply": True},
    )
    assert pause_apply.status_code == 201
    catalog = client.get(f"/api/vendors/{seeded['vendor_id']}/catalog").get_json()
    tomato_entry = next(it for it in catalog if it["product_name"] == "Tomato")
    assert tomato_entry["available"] is False

    # Resume tomato via chat
    resume_apply = client.post(
        f"/api/vendors/{seeded['vendor_id']}/chat-catalog",
        headers=vendor_headers,
        json={"message": "resume tomato", "apply": True},
    )
    assert resume_apply.status_code == 201
    catalog_after = client.get(f"/api/vendors/{seeded['vendor_id']}/catalog").get_json()
    tomato_after = next(it for it in catalog_after if it["product_name"] == "Tomato")
    assert tomato_after["available"] is True

    # Customer remove item & set quantity actions
    remove_res = client.post(
        "/api/customer/chat-order",
        headers=buyer_headers,
        json={"vendor_id": seeded["vendor_id"], "message": "remove thakkali"},
    )
    assert remove_res.status_code == 200
    assert remove_res.get_json()["matched_items"][0]["action"] == "remove"

    # Place a pending order and cancel it via chat ("cancel last order")
    placed = client.post(
        "/api/orders",
        headers=buyer_headers,
        json={
            "buyer_id": seeded["buyer_id"],
            "vendor_id": seeded["vendor_id"],
            "mode": "pickup",
            "items": [{"product_id": tomato_after["product_id"], "quantity": 1}],
        },
    )
    assert placed.status_code == 201
    order_id = placed.get_json()["id"]

    cancel_chat = client.post(
        "/api/customer/chat-order",
        headers=buyer_headers,
        json={"vendor_id": seeded["vendor_id"], "message": "cancel last order"},
    )
    assert cancel_chat.status_code == 200
    assert cancel_chat.get_json()["intent"] == "cancel_last_order"
    my_orders = client.get("/api/orders", headers=buyer_headers).get_json()
    cancelled = next(o for o in my_orders if o["id"] == order_id)
    assert cancelled["status"] == "cancelled"


def test_gemini_vision_scan_and_apply(client, seeded, monkeypatch):
    import io
    import app as app_module

    vendor_headers = login(client, "9000000000", "vendorpass")

    # 1. Unavailable when GEMINI_API_KEY / deterministic mode is active
    monkeypatch.setattr(app_module, "is_vision_enabled", lambda: False)
    unavail = client.post(
        f"/api/vendors/{seeded['vendor_id']}/vision-scan",
        headers=vendor_headers,
        data={"file": (io.BytesIO(b"\xff\xd8\xff\xe0fakejpg"), "bill.jpg"), "mode": "bill"},
        content_type="multipart/form-data",
    )
    assert unavail.status_code == 503
    assert unavail.get_json()["error"] == "vision_unavailable"

    # 2. Mock Vision scan of a mandi bill with Tanglish item + uploaded image
    monkeypatch.setattr(app_module, "is_vision_enabled", lambda: True)
    monkeypatch.setattr(
        app_module,
        "scan_produce_or_bill_image",
        lambda image_bytes, mime_type="image/jpeg", mode="auto", existing_products=None, vendor_catalog=None: {
            "detected_type": "mandi_bill",
            "summary": "Detected 2 items from mandi bill.",
            "provider": "gemini",
            "model": "gemini-2.5-flash",
            "items": [
                {
                    "input_text": "thakkali",
                    "action": "upsert",
                    "raw_name": "thakkali",
                    "product_id": seeded["product_id"],
                    "name": "Tomato",
                    "name_ta": "தக்காளி",
                    "name_hi": "टमाटर",
                    "unit": "kg",
                    "price": 40.0,
                    "stock": 25.0,
                    "quantity": 25.0,
                    "unit_cost": 28.0,
                    "is_new_product": False,
                    "confidence": 0.95,
                },
                {
                    "input_text": "vendakkai",
                    "action": "upsert",
                    "raw_name": "vendakkai",
                    "product_id": None,
                    "name": "Ladies Finger",
                    "name_ta": "வெண்டைக்காய்",
                    "name_hi": "भिंडी",
                    "unit": "kg",
                    "price": 50.0,
                    "stock": 10.0,
                    "quantity": 10.0,
                    "unit_cost": 34.0,
                    "is_new_product": True,
                    "confidence": 0.91,
                },
            ],
        },
    )

    scan_resp = client.post(
        f"/api/vendors/{seeded['vendor_id']}/vision-scan",
        headers=vendor_headers,
        data={"file": (io.BytesIO(b"\xff\xd8\xff\xe0fakejpg"), "mandi.jpg"), "mode": "bill"},
        content_type="multipart/form-data",
    )
    assert scan_resp.status_code == 200
    scan_json = scan_resp.get_json()
    assert scan_json["detected_type"] == "mandi_bill"
    assert len(scan_json["items"]) == 2
    assert scan_json["scanned_image_url"].startswith("/api/uploads/")

    # 3. Apply scanned items to BOTH catalog & DailyStock
    apply_resp = client.post(
        f"/api/vendors/{seeded['vendor_id']}/vision-apply",
        headers=vendor_headers,
        json={
            "target": "both",
            "scanned_image_url": scan_json["scanned_image_url"],
            "items": scan_json["items"],
        },
    )
    assert apply_resp.status_code == 201
    apply_json = apply_resp.get_json()
    assert apply_json["applied_count"] == 2
    assert len(apply_json["catalog_items"]) == 2
    assert len(apply_json["stock_entries"]) == 2
    assert apply_json["catalog_items"][0]["image_url"] == scan_json["scanned_image_url"]

    stock_rows = client.get(f"/api/vendors/{seeded['vendor_id']}/stock", headers=vendor_headers).get_json()
    by_name = {row["product"]: row for row in stock_rows}
    assert by_name["Tomato"]["purchased_qty"] == 25.0
    assert by_name["Tomato"]["unit_cost"] == 28.0
    assert by_name["Ladies Finger"]["purchased_qty"] == 10.0
    assert by_name["Ladies Finger"]["unit_cost"] == 34.0


def test_fcm_push_registration_order_trigger_and_storage_status(client, seeded, monkeypatch):
    import app as app_module

    vendor_headers = login(client, "9000000000", "vendorpass")
    buyer_headers = login(client, "9000000001", "buyerpass")

    # 1. Storage status & notification status
    stor = client.get("/api/storage/status", headers=vendor_headers)
    assert stor.status_code == 200
    assert stor.get_json()["provider"] in {"local_disk", "cloudflare_r2", "s3"}

    # 2. Register vendor FCM device token
    reg = client.post(
        "/api/notifications/register",
        headers=vendor_headers,
        json={"token": "fcm_vendor_test_token_123", "platform": "android", "device_name": "Pixel"},
    )
    assert reg.status_code == 201
    assert reg.get_json()["registered"] is True

    status_resp = client.get("/api/notifications/status", headers=vendor_headers)
    assert status_resp.status_code == 200
    assert status_resp.get_json()["registered_devices"] == 1

    # 3. Ensure vendor has a sellable product and capture push notification when buyer orders
    cat = client.post(
        f"/api/vendors/{seeded['vendor_id']}/catalog",
        headers=vendor_headers,
        json={"product_id": seeded["product_id"], "price": 40, "stock": 10, "available": True},
    )
    assert cat.status_code == 201

    sent_pushes = []
    monkeypatch.setattr(app_module, "is_fcm_configured", lambda: True)

    def _fake_send(tokens, title, body, data=None):
        sent_pushes.append({"tokens": tokens, "title": title, "body": body, "data": data})
        return {"sent": len(tokens), "failed": 0, "unregistered_tokens": []}

    monkeypatch.setattr(app_module, "send_push_to_tokens", _fake_send)

    order_resp = client.post(
        "/api/orders",
        headers=buyer_headers,
        json={
            "buyer_id": seeded["buyer_id"],
            "vendor_id": seeded["vendor_id"],
            "mode": "pickup",
            "items": [{"product_id": seeded["product_id"], "quantity": 2}],
        },
    )
    assert order_resp.status_code == 201
    assert len(sent_pushes) == 1
    assert sent_pushes[0]["tokens"] == ["fcm_vendor_test_token_123"]
    assert "New order" in sent_pushes[0]["title"]

    # 3b. Diagnostic test push endpoint
    diag = client.post("/api/notifications/test", headers=vendor_headers)
    assert diag.status_code == 200
    diag_data = diag.get_json()
    assert diag_data["ok"] is True
    assert diag_data["sent"] == 1
    assert len(sent_pushes) == 2

    # 4. Unregister token on logout
    unreg = client.delete(
        "/api/notifications/register",
        headers=vendor_headers,
        json={"token": "fcm_vendor_test_token_123"},
    )
    assert unreg.status_code == 200
    assert unreg.get_json()["removed"] == 1


def test_end_to_end_order_booking_status_payment_and_direct_messages(client, seeded):
    vendor_headers = login(client, "9000000000", "vendorpass")
    buyer_headers = login(client, "9000000001", "buyerpass")

    # Stock a catalog product
    assert client.post(
        f"/api/vendors/{seeded['vendor_id']}/catalog",
        headers=vendor_headers,
        json={"product_id": seeded["product_id"], "price": 40, "stock": 12, "available": True},
    ).status_code == 201

    # 1. Customer places order -> Vendor receives order_new + Customer receives order_booking
    order_res = client.post(
        "/api/orders",
        headers=buyer_headers,
        json={
            "buyer_id": seeded["buyer_id"],
            "vendor_id": seeded["vendor_id"],
            "mode": "pickup",
            "items": [{"product_id": seeded["product_id"], "quantity": 2}],
        },
    )
    assert order_res.status_code == 201
    order_id = order_res.get_json()["id"]

    v_inbox = client.get("/api/messages", headers=vendor_headers).get_json()
    c_inbox = client.get("/api/messages", headers=buyer_headers).get_json()
    assert any(m["category"] == "order_new" and m["order_id"] == order_id for m in v_inbox["messages"])
    assert any(m["category"] == "order_booking" and m["order_id"] == order_id for m in c_inbox["messages"])

    # 2. Vendor accepts -> both Customer and Vendor get order_accepted
    assert client.patch(
        f"/api/orders/{order_id}/status",
        headers=vendor_headers,
        json={"status": "accepted"},
    ).status_code == 200
    c_inbox_acc = client.get("/api/messages", headers=buyer_headers).get_json()
    v_inbox_acc = client.get("/api/messages", headers=vendor_headers).get_json()
    assert any(m["category"] == "order_accepted" and m["order_id"] == order_id for m in c_inbox_acc["messages"])
    assert any(m["category"] == "order_accepted" and m["order_id"] == order_id for m in v_inbox_acc["messages"])

    # 2b. Vendor updates store & catalog -> both Vendor and linked Customer receive updates
    assert client.patch(
        f"/api/vendors/{seeded['vendor_id']}",
        headers=vendor_headers,
        json={"opening_hours": "08:00-21:00"},
    ).status_code == 200
    assert client.post(
        f"/api/vendors/{seeded['vendor_id']}/catalog",
        headers=vendor_headers,
        json={"product_id": seeded["product_id"], "price": 45, "stock": 15, "available": True},
    ).status_code == 201
    c_store_cats = {m["category"] for m in client.get("/api/messages", headers=buyer_headers).get_json()["messages"]}
    v_store_cats = {m["category"] for m in client.get("/api/messages", headers=vendor_headers).get_json()["messages"]}
    assert {"store_update", "catalog_update"} <= c_store_cats
    assert {"store_update", "catalog_update"} <= v_store_cats

    # 3. Vendor fulfills with UPI -> Customer gets order_delivered + payment receipt, Vendor gets payment receipt
    assert client.patch(
        f"/api/orders/{order_id}/status",
        headers=vendor_headers,
        json={"status": "fulfilled", "payment_mode": "upi"},
    ).status_code == 200
    c_inbox_ful = client.get("/api/messages", headers=buyer_headers).get_json()
    v_inbox_ful = client.get("/api/messages", headers=vendor_headers).get_json()
    assert any(m["category"] == "order_delivered" and m["order_id"] == order_id for m in c_inbox_ful["messages"])
    assert any(m["category"] == "payment" and m["order_id"] == order_id for m in c_inbox_ful["messages"])
    assert any(m["category"] == "payment" and m["order_id"] == order_id for m in v_inbox_ful["messages"])

    # 4. Direct order messages between customer and vendor
    assert client.post(
        "/api/messages/send",
        headers=buyer_headers,
        json={"order_id": order_id, "message": "Reached near the stall"},
    ).status_code == 201
    assert client.post(
        "/api/messages/send",
        headers=vendor_headers,
        json={"order_id": order_id, "message": "Packed and ready!"},
    ).status_code == 201
    assert any(
        m["category"] == "direct_message" and "Reached near the stall" in m["body"]
        for m in client.get("/api/messages", headers=vendor_headers).get_json()["messages"]
    )
    assert any(
        m["category"] == "direct_message" and "Packed and ready!" in m["body"]
        for m in client.get("/api/messages", headers=buyer_headers).get_json()["messages"]
    )

    # 5. Pre-order booking + vendor confirmation with token UPI -> Customer gets both messages
    demand_res = client.post(
        "/api/demand",
        headers=buyer_headers,
        json={
            "vendor_id": seeded["vendor_id"],
            "product_id": seeded["product_id"],
            "quantity": 3,
            "requested_for_date": "2026-12-01",
        },
    )
    assert demand_res.status_code == 201
    demand_id = demand_res.get_json()["id"]
    assert client.patch(
        f"/api/demand/{demand_id}/confirm",
        headers=vendor_headers,
        json={"token_paid": True},
    ).status_code == 200
    c_cats = {m["category"] for m in client.get("/api/messages", headers=buyer_headers).get_json()["messages"]}
    assert {"preorder_booking", "preorder_confirmed"} <= c_cats

    # 6. Mark single & all messages read
    c_msgs = client.get("/api/messages", headers=buyer_headers).get_json()["messages"]
    assert client.patch(f"/api/messages/{c_msgs[0]['id']}/read", headers=buyer_headers).status_code == 200
    assert client.post("/api/messages/read-all", headers=buyer_headers).status_code == 200
    assert client.get("/api/messages", headers=buyer_headers).get_json()["unread_count"] == 0


def test_live_order_tracking_delivery_stages_and_branded_whatsapp(client, seeded, monkeypatch):
    import messaging as messaging_module

    vendor_headers = login(client, "9000000000", "vendorpass")
    buyer_headers = login(client, "9000000001", "buyerpass")

    monkeypatch.setenv("PUBLIC_APP_URL", "https://veggie.example.com")
    monkeypatch.setenv("WHATSAPP_BUSINESS_NAME", "Veggie Vendor")
    monkeypatch.setenv("WHATSAPP_TOKEN", "wa_test_token")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "123456789")

    wa_sent = []

    def _fake_wa(phone_e164, *, brand_name, title, body, tracking_url=None):
        wa_sent.append({
            "phone": phone_e164,
            "brand": brand_name,
            "title": title,
            "body": body,
            "tracking_url": tracking_url,
        })
        return True

    monkeypatch.setattr(messaging_module, "_send_whatsapp_cloud_message", _fake_wa)

    # Stock a product & create a delivery order
    assert client.post(
        f"/api/vendors/{seeded['vendor_id']}/catalog",
        headers=vendor_headers,
        json={"product_id": seeded["product_id"], "price": 50, "stock": 10, "available": True},
    ).status_code == 201

    order_resp = client.post(
        "/api/orders",
        headers=buyer_headers,
        json={
            "buyer_id": seeded["buyer_id"],
            "vendor_id": seeded["vendor_id"],
            "mode": "delivery",
            "items": [{"product_id": seeded["product_id"], "quantity": 2}],
        },
    )
    assert order_resp.status_code == 201
    order_data = order_resp.get_json()
    order_id = order_data["id"]
    tracking_code = order_data["tracking_code"]
    assert tracking_code.startswith("VV")
    assert order_data["full_tracking_url"] == f"https://veggie.example.com/track/{tracking_code}"
    assert "https%3A//veggie.example.com/track/" in order_data["whatsapp_share_url"]

    # Branded WhatsApp alerts triggered for both vendor & customer with live tracking URL
    assert len(wa_sent) == 2
    assert all(f"https://veggie.example.com/track/{tracking_code}" == item["tracking_url"] for item in wa_sent)
    assert any("Veggie Vendor" in item["brand"] for item in wa_sent)

    # Vendor updates delivery stage: packing -> out_for_delivery -> delivered
    pack_resp = client.patch(
        f"/api/orders/{order_id}/tracking",
        headers=vendor_headers,
        json={"stage": "packing", "note": "Packing fresh tomatoes"},
    )
    assert pack_resp.status_code == 200
    assert pack_resp.get_json()["delivery_stage"] == "packing"

    ofd_resp = client.patch(
        f"/api/orders/{order_id}/tracking",
        headers=vendor_headers,
        json={"stage": "out_for_delivery", "note": "Rider left stall"},
    )
    assert ofd_resp.status_code == 200
    assert ofd_resp.get_json()["delivery_stage"] == "out_for_delivery"

    deliv_resp = client.patch(
        f"/api/orders/{order_id}/tracking",
        headers=vendor_headers,
        json={"stage": "delivered", "payment_mode": "upi", "note": "Handed over at gate"},
    )
    assert deliv_resp.status_code == 200
    assert deliv_resp.get_json()["status"] == "fulfilled"
    assert deliv_resp.get_json()["delivery_stage"] == "delivered"

    # Public tracking link (/api/track/<code>) works without login & shows full timeline
    public_track = client.get(f"/api/track/{tracking_code.lower()}")
    assert public_track.status_code == 200
    t_json = public_track.get_json()
    assert t_json["order_id"] == order_id
    assert t_json["delivery_stage"] == "delivered"
    assert t_json["tracking_note"] == "Handed over at gate"
    stages = [ev["stage"] for ev in t_json["events"]]
    assert stages == ["placed", "packing", "out_for_delivery", "delivered"]
    assert "9000000000" not in str(t_json)
    assert "9000000001" not in str(t_json)


def test_whatsapp_webhook_and_activate_url(client, seeded, monkeypatch):
    import hashlib
    import hmac
    import json
    import app as app_module

    vendor_headers = login(client, "9000000000", "vendorpass")
    buyer_headers = login(client, "9000000001", "buyerpass")

    monkeypatch.setenv("WHATSAPP_BUSINESS_NUMBER", "+919876543210")
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "verify-veggie-123")
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "wa-app-secret-xyz")
    monkeypatch.setenv("PUBLIC_APP_URL", "https://veggie.example.com")

    # 1. Channels expose 1-tap Activate WhatsApp Alerts URL
    inbox = client.get("/api/messages", headers=buyer_headers).get_json()
    assert inbox["channels"]["whatsapp_webhook"] is True
    assert inbox["channels"]["whatsapp_activate_url"].startswith("https://wa.me/919876543210?text=")

    # 2. Meta webhook GET verification challenge
    bad_verify = client.get(
        "/api/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=wrong&hub.challenge=999"
    )
    assert bad_verify.status_code == 403
    ok_verify = client.get(
        "/api/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=verify-veggie-123&hub.challenge=12345"
    )
    assert ok_verify.status_code == 200
    assert ok_verify.get_data(as_text=True) == "12345"

    # 3. Place an order so webhook can attach tracking & forward replies to vendor
    assert client.post(
        f"/api/vendors/{seeded['vendor_id']}/catalog",
        headers=vendor_headers,
        json={"product_id": seeded["product_id"], "price": 40, "stock": 10, "available": True},
    ).status_code == 201
    order_res = client.post(
        "/api/orders",
        headers=buyer_headers,
        json={
            "buyer_id": seeded["buyer_id"],
            "vendor_id": seeded["vendor_id"],
            "mode": "pickup",
            "items": [{"product_id": seeded["product_id"], "quantity": 1}],
        },
    )
    order_id = order_res.get_json()["id"]
    tracking_code = order_res.get_json()["tracking_code"]

    replies = []
    monkeypatch.setattr(
        app_module,
        "send_whatsapp_text_reply",
        lambda phone, text: replies.append({"phone": phone, "text": text}) or True,
    )

    # 4. Signed webhook POST with customer reply forwards to vendor inbox + sends 24h reply with tracking link
    body_dict = {
        "object": "whatsapp_business_account",
        "entry": [{
            "changes": [{
                "value": {
                    "messages": [{
                        "from": "919000000001",
                        "id": "wamid.1",
                        "type": "text",
                        "text": {"body": "Will reach stall at 6pm"},
                    }]
                }
            }]
        }],
    }
    raw_bytes = json.dumps(body_dict).encode("utf-8")
    sig = "sha256=" + hmac.new(b"wa-app-secret-xyz", raw_bytes, hashlib.sha256).hexdigest()

    bad_sig_resp = client.post(
        "/api/webhooks/whatsapp",
        data=raw_bytes,
        content_type="application/json",
        headers={"X-Hub-Signature-256": "sha256=deadbeef"},
    )
    assert bad_sig_resp.status_code == 403

    hook_resp = client.post(
        "/api/webhooks/whatsapp",
        data=raw_bytes,
        content_type="application/json",
        headers={"X-Hub-Signature-256": sig},
    )
    assert hook_resp.status_code == 200
    assert hook_resp.get_json()["processed"] == 1
    assert len(replies) == 1
    assert f"https://veggie.example.com/track/{tracking_code}" in replies[0]["text"]

    v_msgs = client.get("/api/messages", headers=vendor_headers).get_json()["messages"]
    assert any(
        m["category"] == "direct_message" and "Will reach stall at 6pm" in m["body"] and m["order_id"] == order_id
        for m in v_msgs
    )

    # 5. Template messaging auto-uses en_US for jaspers_market_order_confirmation_v1 and collapses newlines
    import messaging as messaging_module

    sent_payloads = []
    monkeypatch.setenv("WHATSAPP_TOKEN", "wa-token-test")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "1234567890")
    monkeypatch.setenv("WHATSAPP_TEMPLATE_NAME", "jaspers_market_order_confirmation_v1")
    monkeypatch.delenv("WHATSAPP_TEMPLATE_LANG", raising=False)

    class _DummyResp:
        status_code = 200
        text = "{}"

    monkeypatch.setattr(
        messaging_module.httpx,
        "post",
        lambda url, headers=None, json=None, timeout=6.0: sent_payloads.append(json) or _DummyResp(),
    )
    ok_tpl = messaging_module._send_whatsapp_cloud_message(
        "+919000000001",
        brand_name="Veggie Vendor",
        title="Order #1\nAccepted",
        body="Total\t₹40.00",
        tracking_url="https://veggie.example.com/track/ABC",
    )
    assert ok_tpl is True
    assert sent_payloads[0]["template"]["name"] == "jaspers_market_order_confirmation_v1"
    assert sent_payloads[0]["template"]["language"]["code"] == "en_US"
    body_params = sent_payloads[0]["template"]["components"][0]["parameters"]
    assert len(body_params) == 3
    assert body_params[0]["text"] == "Veggie Vendor"
    assert "\n" not in body_params[1]["text"] and "\t" not in body_params[2]["text"]


def test_password_reset_requires_otp_prevents_enumeration_and_change_password(client, seeded, monkeypatch):
    import re
    import app as app_module

    # 1. Unknown phone returns uniform 200 (no account enumeration)
    missing = client.post("/api/auth/reset-password/request", json={"phone": "9999988888"})
    assert missing.status_code == 200
    assert missing.get_json()["otp_delivered"] is False

    # 2. Request reset without external SMS/Push -> otp_delivered is False, account_name fallback is BLOCKED
    req1 = client.post("/api/auth/reset-password/request", json={"phone": "9000000001"})
    assert req1.status_code == 200
    assert req1.get_json()["otp_delivered"] is False

    blocked_fallback = client.post(
        "/api/auth/reset-password/confirm",
        json={"phone": "9000000001", "account_name": "Test Buyer", "new_password": "newpass123"},
    )
    assert blocked_fallback.status_code == 400
    assert client.post("/api/auth/login", json={"phone": "9000000001", "password": "buyerpass"}).status_code == 200

    # 3. Unknown phone confirm returns generic 400 invalid_verification (no 404 enumeration)
    unknown_confirm = client.post(
        "/api/auth/reset-password/confirm",
        json={"phone": "9999988888", "otp": "123456", "new_password": "newpass123"},
    )
    assert unknown_confirm.status_code == 400
    assert unknown_confirm.get_json()["error"] == "invalid_verification"

    # 4. Short passwords (< 8 chars) rejected uniformly on reset and change-password
    short_reset = client.post(
        "/api/auth/reset-password/confirm",
        json={"phone": "9000000001", "otp": "123456", "new_password": "short"},
    )
    assert short_reset.status_code == 400
    assert short_reset.get_json()["error"] == "password_too_short"

    # 5. Signed-in change password (enforcing 8+ chars)
    buyer_login = client.post("/api/auth/login", json={"phone": "9000000001", "password": "buyerpass"})
    buyer_headers = {"Authorization": f"Bearer {buyer_login.get_json()['token']}"}
    short_chg = client.post(
        "/api/auth/change-password",
        headers=buyer_headers,
        json={"current_password": "buyerpass", "new_password": "1234"},
    )
    assert short_chg.status_code == 400
    bad_chg = client.post(
        "/api/auth/change-password",
        headers=buyer_headers,
        json={"current_password": "wrong", "new_password": "finalpass1"},
    )
    assert bad_chg.status_code == 400
    ok_chg = client.post(
        "/api/auth/change-password",
        headers=buyer_headers,
        json={"current_password": "buyerpass", "new_password": "finalpass1"},
    )
    assert ok_chg.status_code == 200
    assert client.post("/api/auth/login", json={"phone": "9000000001", "password": "finalpass1"}).status_code == 200

    # 6. When external OTP channel delivers, strict 6-digit OTP succeeds and account_name fails
    captured_otps = []
    orig_notify = app_module._notify_user

    def _mock_notify_with_fcm(user_id, *, role, category, title, body, **kwargs):
        res = orig_notify(user_id, role=role, category=category, title=title, body=body, **kwargs)
        m = re.search(r"\b(\d{6})\b", body)
        if m:
            captured_otps.append(m.group(1))
        if res is not None:
            res["channels"] = ["in_app", "fcm_push"]
        return res

    monkeypatch.setattr(app_module, "_notify_user", _mock_notify_with_fcm)
    req2 = client.post("/api/auth/reset-password/request", json={"phone": "9000000001"})
    assert req2.status_code == 200
    assert req2.get_json()["otp_delivered"] is True
    assert len(captured_otps) == 1

    name_only = client.post(
        "/api/auth/reset-password/confirm",
        json={"phone": "9000000001", "account_name": "Test Buyer", "new_password": "otpReset99"},
    )
    assert name_only.status_code == 400

    otp_ok = client.post(
        "/api/auth/reset-password/confirm",
        json={"phone": "9000000001", "otp": captured_otps[0], "new_password": "otpReset99"},
    )
    assert otp_ok.status_code == 200
    assert client.post("/api/auth/login", json={"phone": "9000000001", "password": "otpReset99"}).status_code == 200
