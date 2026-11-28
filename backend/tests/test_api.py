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


def test_list_vendors_and_buyers(client, seeded):
    resp = client.get("/api/vendors")
    assert resp.status_code == 200
    vendors = resp.get_json()
    assert isinstance(vendors, list)
    assert any(v["id"] == seeded["vendor_id"] for v in vendors)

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
            "password": "secret",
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
            "password": "secret",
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
            "password": "secret",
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
