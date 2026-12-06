"""Security, RBAC, IDOR, negative input, and order/stock edge-case tests."""
from datetime import date, timedelta
import io
import pytest

from models import DemandRequest, Order, Product, VendorProduct, db


def _login(client, phone, password):
    resp = client.post("/api/auth/login", json={"phone": phone, "password": password})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.get_json()['token']}"}


def _register_vendor(client, name, phone):
    resp = client.post(
        "/api/auth/register",
        json={"name": name, "phone": phone, "password": "vendorpass", "role": "vendor"},
    )
    assert resp.status_code == 201
    body = resp.get_json()
    return body["profile"]["id"], {"Authorization": f"Bearer {body['token']}"}


def _register_customer(client, name, phone):
    resp = client.post(
        "/api/auth/register",
        json={"name": name, "phone": phone, "password": "buyerpass", "role": "customer"},
    )
    assert resp.status_code == 201
    body = resp.get_json()
    return body["profile"]["id"], {"Authorization": f"Bearer {body['token']}"}


@pytest.mark.smoke
@pytest.mark.security
def test_unauthenticated_and_invalid_jwt_rejected(client, seeded):
    vid = seeded["vendor_id"]
    protected = [
        ("get", "/api/auth/me"),
        ("post", "/api/stock"),
        ("get", f"/api/vendors/{vid}/stock"),
        ("get", f"/api/vendors/{vid}/summary"),
        ("post", "/api/orders"),
        ("get", "/api/orders"),
        ("post", "/api/demand"),
        ("post", f"/api/vendors/{vid}/assistant"),
        ("post", f"/api/vendors/{vid}/assistant/resume"),
        ("get", f"/api/vendors/{vid}/anomalies"),
        ("get", f"/api/vendors/{vid}/eval"),
        ("get", "/api/messages"),
        ("post", "/api/support/feedback"),
    ]
    for method, path in protected:
        resp = getattr(client, method)(path)
        assert resp.status_code == 401, f"{method.upper()} {path} should require auth"

    bad_hdr = {"Authorization": "Bearer not-a-valid-jwt"}
    assert client.get("/api/auth/me", headers=bad_hdr).status_code == 401


@pytest.mark.security
@pytest.mark.regression
def test_role_isolation_vendor_vs_customer(client, seeded):
    vid = seeded["vendor_id"]
    vendor_hdr = _login(client, "9000000000", "vendorpass")
    buyer_hdr = _login(client, "9000000001", "buyerpass")

    # Customer blocked from vendor-only endpoints
    for method, path, payload in [
        ("post", "/api/products", {"name": "Spinach"}),
        ("post", "/api/stock", {"vendor_id": vid, "product_id": seeded["product_id"]}),
        ("get", f"/api/vendors/{vid}/orders", None),
        ("get", f"/api/vendors/{vid}/transactions", None),
        ("get", f"/api/vendors/{vid}/anomalies", None),
        ("get", f"/api/vendors/{vid}/eval", None),
        ("post", f"/api/vendors/{vid}/assistant", {"question": "profit"}),
        ("get", "/api/buyers", None),
    ]:
        kwargs = {"headers": buyer_hdr}
        if payload is not None:
            kwargs["json"] = payload
        resp = getattr(client, method)(path, **kwargs)
        assert resp.status_code == 403, f"Customer allowed on {method.upper()} {path}"

    # Vendor blocked from customer-only endpoints
    for method, path, payload in [
        ("post", "/api/orders", {"vendor_id": vid, "items": [{"product_id": seeded["product_id"], "quantity": 1}]}),
        ("post", "/api/demand", {"vendor_id": vid, "product_id": seeded["product_id"], "quantity": 1, "requested_for_date": date.today().isoformat()}),
        ("get", "/api/demand", None),
        ("post", "/api/customer/chat-order", {"vendor_id": vid, "message": "tomato 1kg"}),
    ]:
        kwargs = {"headers": vendor_hdr}
        if payload is not None:
            kwargs["json"] = payload
        resp = getattr(client, method)(path, **kwargs)
        assert resp.status_code == 403, f"Vendor allowed on {method.upper()} {path}"


@pytest.mark.security
@pytest.mark.regression
def test_cross_vendor_and_cross_customer_idor(app, client, seeded):
    vid_a = seeded["vendor_id"]
    vendor_a_hdr = _login(client, "9000000000", "vendorpass")
    buyer_a_hdr = _login(client, "9000000001", "buyerpass")

    vid_b, vendor_b_hdr = _register_vendor(client, "Vendor B", "9111111111")
    _bid_b, buyer_b_hdr = _register_customer(client, "Buyer B", "9222222222")
    assert vid_b != vid_a

    # Vendor A sets up catalog + photo + demand + order + HITL thread
    assert client.post(
        f"/api/vendors/{vid_a}/catalog",
        headers=vendor_a_hdr,
        json={"product_id": seeded["product_id"], "price": 40, "stock": 10, "available": True},
    ).status_code == 201
    photo = client.post(
        f"/api/vendors/{vid_a}/photos",
        headers=vendor_a_hdr,
        json={"url": "https://example.com/tomato.jpg", "caption": "Fresh"},
    ).get_json()
    order = client.post(
        "/api/orders",
        headers=buyer_a_hdr,
        json={"vendor_id": vid_a, "mode": "pickup", "items": [{"product_id": seeded["product_id"], "quantity": 2}]},
    ).get_json()

    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    demand = client.post(
        "/api/demand",
        headers=buyer_a_hdr,
        json={"vendor_id": vid_a, "product_id": seeded["product_id"], "quantity": 3, "requested_for_date": tomorrow},
    ).get_json()

    paused = client.post(
        f"/api/vendors/{vid_a}/assistant",
        headers=vendor_a_hdr,
        json={"question": "Confirm pending preorders"},
    ).get_json()
    assert paused["status"] == "interrupted"
    thread_id = paused["thread_id"]

    # Vendor B cannot access or mutate Vendor A resources (403)
    vendor_b_forbidden = [
        ("get", f"/api/vendors/{vid_a}/stock", None),
        ("post", f"/api/vendors/{vid_a}/stock/copy-previous", {}),
        ("post", f"/api/vendors/{vid_a}/catalog", {"product_id": seeded["product_id"], "price": 1}),
        ("post", f"/api/vendors/{vid_a}/photos", {"url": "https://example.com/x.jpg"}),
        ("delete", f"/api/vendors/{vid_a}/photos/{photo['id']}", None),
        ("post", f"/api/vendors/{vid_a}/payment-qr", {"url": "https://example.com/qr.png"}),
        ("delete", f"/api/vendors/{vid_a}/payment-qr", None),
        ("get", f"/api/vendors/{vid_a}/orders", None),
        ("patch", f"/api/orders/{order['id']}/status", {"status": "accepted"}),
        ("patch", f"/api/orders/{order['id']}/tracking", {"stage": "packing"}),
        ("patch", f"/api/demand/{demand['id']}/confirm", {"token_paid": True}),
        ("get", f"/api/vendors/{vid_a}/transactions", None),
        ("post", "/api/transactions", {"vendor_id": vid_a, "amount": 50}),
        ("post", f"/api/vendors/{vid_a}/assistant", {"question": "profit"}),
        ("post", f"/api/vendors/{vid_a}/assistant/stream", {"question": "profit"}),
        ("post", "/api/messages/send", {"order_id": order["id"], "message": "hi"}),
    ]
    for method, path, payload in vendor_b_forbidden:
        kwargs = {"headers": vendor_b_hdr}
        if payload is not None:
            kwargs["json"] = payload
        resp = getattr(client, method)(path, **kwargs)
        assert resp.status_code == 403, f"IDOR on {method.upper()} {path}: got {resp.status_code}"

    # Vendor B cannot hijack Vendor A's HITL thread_id using Vendor B's own URL
    hijack = client.post(
        f"/api/vendors/{vid_b}/assistant/resume",
        headers=vendor_b_hdr,
        json={"thread_id": thread_id, "approved": True, "token_paid": True},
    )
    assert hijack.status_code == 403
    with app.app_context():
        assert db.session.get(DemandRequest, demand["id"]).status == "pending"

    # Customer B cannot cancel, read/mark messages for, or message Customer A's order
    assert client.patch(
        f"/api/orders/{order['id']}/status",
        headers=buyer_b_hdr,
        json={"status": "cancelled"},
    ).status_code == 403
    assert client.post(
        "/api/messages/send",
        headers=buyer_b_hdr,
        json={"order_id": order["id"], "message": "spoof"},
    ).status_code == 403

    # Customer A's notification cannot be marked read by Customer B
    a_msgs = client.get("/api/messages", headers=buyer_a_hdr).get_json()["messages"]
    assert len(a_msgs) >= 1
    assert client.patch(f"/api/messages/{a_msgs[0]['id']}/read", headers=buyer_b_hdr).status_code == 403


@pytest.mark.regression
def test_chat_cancel_order_restores_stock_and_public_tracking_sanitized(app, client, seeded):
    vid = seeded["vendor_id"]
    vendor_hdr = _login(client, "9000000000", "vendorpass")
    buyer_hdr = _login(client, "9000000001", "buyerpass")

    assert client.post(
        f"/api/vendors/{vid}/catalog",
        headers=vendor_hdr,
        json={"product_id": seeded["product_id"], "price": 30, "stock": 10, "available": True},
    ).status_code == 201

    placed = client.post(
        "/api/orders",
        headers=buyer_hdr,
        json={"vendor_id": vid, "mode": "pickup", "items": [{"product_id": seeded["product_id"], "quantity": 4}]},
    )
    assert placed.status_code == 201
    order_body = placed.get_json()
    tracking_code = order_body["tracking_code"]

    # Stock dropped from 10 to 6
    with app.app_context():
        vp = VendorProduct.query.filter_by(vendor_id=vid, product_id=seeded["product_id"]).first()
        assert vp.stock == 6.0

    # Cancel via customer chat -> must restore stock back to 10
    cancel = client.post(
        "/api/customer/chat-order",
        headers=buyer_hdr,
        json={"vendor_id": vid, "message": "cancel last order"},
    )
    assert cancel.status_code == 200
    assert cancel.get_json()["cancelled_order_id"] == order_body["id"]
    with app.app_context():
        vp = VendorProduct.query.filter_by(vendor_id=vid, product_id=seeded["product_id"]).first()
        assert vp.stock == 10.0

    # Public tracking endpoint works without auth and omits buyer PII
    pub = client.get(f"/api/track/{tracking_code}")
    assert pub.status_code == 200
    pub_json = pub.get_json()
    assert pub_json["status"] == "cancelled"
    assert "buyer_name" not in pub_json
    assert "9000000001" not in str(pub_json)
    assert client.get("/api/track/VVUNKNOWN99").status_code == 404


@pytest.mark.regression
def test_negative_and_boundary_inputs_across_endpoints(client, seeded, monkeypatch):
    vid = seeded["vendor_id"]
    vendor_hdr = _login(client, "9000000000", "vendorpass")
    buyer_hdr = _login(client, "9000000001", "buyerpass")

    # Auth register boundaries
    assert client.post("/api/auth/register", json={"name": "A", "phone": "9333333333", "password": "123", "role": "customer"}).status_code == 400
    assert client.post("/api/auth/register", json={"name": "A", "phone": "9333333334", "password": "password123", "role": "admin"}).status_code == 400

    # Negative stock values & invalid date
    assert client.post("/api/stock", headers=vendor_hdr, json={"vendor_id": vid, "product_id": seeded["product_id"], "purchased_qty": -1}).status_code == 400
    assert client.post("/api/stock", headers=vendor_hdr, json={"vendor_id": vid, "product_id": seeded["product_id"], "unit_cost": -5}).status_code == 400
    assert client.post("/api/stock", headers=vendor_hdr, json={"vendor_id": vid, "product_id": seeded["product_id"], "stock_date": "04-07-2026"}).status_code == 400

    # Vendor settings bounds & unsafe URL scheme
    assert client.patch(f"/api/vendors/{vid}", headers=vendor_hdr, json={"location_lat": 95}).status_code == 400
    assert client.patch(f"/api/vendors/{vid}", headers=vendor_hdr, json={"location_lng": -185}).status_code == 400
    assert client.patch(f"/api/vendors/{vid}", headers=vendor_hdr, json={"payment_qr_url": "javascript:alert(1)"}).status_code == 400

    # Order validation
    assert client.post("/api/orders", headers=buyer_hdr, json={"vendor_id": vid, "items": []}).status_code == 400
    assert client.post("/api/orders", headers=buyer_hdr, json={"vendor_id": vid, "mode": "drone", "items": [{"product_id": seeded["product_id"], "quantity": 1}]}).status_code == 400
    assert client.post("/api/orders", headers=buyer_hdr, json={"vendor_id": vid, "items": [{"product_id": seeded["product_id"], "quantity": 0}]}).status_code == 400

    # Support feedback validation
    assert client.post("/api/support/feedback", headers=buyer_hdr, json={"message": "   "}).status_code == 400
    assert client.post("/api/support/feedback", headers=buyer_hdr, json={"message": "x" * 4001}).status_code == 400
    assert client.post("/api/support/feedback", headers=buyer_hdr, json={"message": "ok", "rating": 6}).status_code == 400
    ok_fb = client.post("/api/support/feedback", headers=buyer_hdr, json={"message": "App is helpful", "category": "unknown_cat"})
    assert ok_fb.status_code == 201
    assert ok_fb.get_json()["ticket"]["category"] == "general"

    # Vision scan missing key -> 503; mocked key with invalid base64 -> 400; vision-apply invalid target -> 400
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert client.post(
        f"/api/vendors/{vid}/vision-scan",
        headers=vendor_hdr,
        json={"image_base64": "YWJj"},
    ).status_code == 503
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-key")
    assert client.post(
        f"/api/vendors/{vid}/vision-scan",
        headers=vendor_hdr,
        json={"image_base64": "!!!not-base64!!!"},
    ).status_code == 400
    assert client.post(
        f"/api/vendors/{vid}/vision-scan",
        headers=vendor_hdr,
        data={"file": (io.BytesIO(b"x" * (5 * 1024 * 1024 + 1)), "big.jpg")},
        content_type="multipart/form-data",
    ).status_code == 400
    assert client.post(
        f"/api/vendors/{vid}/vision-apply",
        headers=vendor_hdr,
        json={"target": "invalid", "items": [{"name": "Tomato", "price": 30}]},
    ).status_code == 400


@pytest.mark.security
def test_login_lockout_and_magic_byte_validation_and_vendor_credits_and_weekly(client, seeded, monkeypatch):
    import app as app_module

    vid = seeded["vendor_id"]
    vendor_hdr = _login(client, "9000000000", "vendorpass")

    # 1. Spoofed image upload (text content with .jpg filename) rejected via magic-byte inspection
    spoof_img = client.post(
        f"/api/vendors/{vid}/photos",
        headers=vendor_hdr,
        data={"file": (io.BytesIO(b"<html>not an image</html>"), "evil.jpg")},
        content_type="multipart/form-data",
    )
    assert spoof_img.status_code == 400
    assert spoof_img.get_json()["error"] == "unsupported_image_type"

    # Spoofed audio upload rejected via magic-byte inspection
    monkeypatch.setattr(app_module, "is_groq_whisper_enabled", lambda: True)
    spoof_audio = client.post(
        "/api/voice/transcribe",
        headers=vendor_hdr,
        data={"audio": (io.BytesIO(b"<script>alert(1)</script>"), "clip.webm")},
        content_type="multipart/form-data",
    )
    assert spoof_audio.status_code == 400
    assert spoof_audio.get_json()["error"] == "unsupported_audio_type"

    # 2. Weekly summary returns 7-day trend + best items
    weekly = client.get(f"/api/vendors/{vid}/weekly-summary", headers=vendor_hdr)
    assert weekly.status_code == 200
    weekly_data = weekly.get_json()
    assert len(weekly_data["days"]) == 7
    assert weekly_data["total_revenue"] > 0

    # 3. Credit ledger ("udhaar") CRUD + isolation + transaction logging on pay
    bad_cred = client.post(f"/api/vendors/{vid}/credits", headers=vendor_hdr, json={"customer_name": "A", "amount": 0})
    assert bad_cred.status_code == 400
    created = client.post(
        f"/api/vendors/{vid}/credits",
        headers=vendor_hdr,
        json={"customer_name": "Ravi Kumar", "customer_phone": "9888877777", "amount": 250.0, "note": "Onions 5kg"},
    )
    assert created.status_code == 201
    cid = created.get_json()["id"]

    listed = client.get(f"/api/vendors/{vid}/credits", headers=vendor_hdr)
    assert listed.status_code == 200
    assert listed.get_json()["unpaid_total"] == 250.0

    # Other vendor cannot access or settle another vendor's credit ledger
    _other_vid, other_hdr = _register_vendor(client, "Other Vendor", "9777766666")
    assert client.get(f"/api/vendors/{vid}/credits", headers=other_hdr).status_code == 403
    assert client.post(f"/api/vendors/{vid}/credits/{cid}/pay", headers=other_hdr, json={"mode": "cash"}).status_code == 403

    settled = client.post(
        f"/api/vendors/{vid}/credits/{cid}/pay",
        headers=vendor_hdr,
        json={"mode": "upi"},
    )
    assert settled.status_code == 200
    assert settled.get_json()["status"] == "paid"
    assert client.get(f"/api/vendors/{vid}/credits", headers=vendor_hdr).get_json()["unpaid_total"] == 0.0

    # 4. Failed login attempts lock out attacker cleanly after 5 wrong tries
    for _ in range(4):
        fail_res = client.post("/api/auth/login", json={"phone": "9000000000", "password": "wrong-password"})
        assert fail_res.status_code == 401
    locked_res = client.post("/api/auth/login", json={"phone": "9000000000", "password": "wrong-password"})
    assert locked_res.status_code == 429
    assert locked_res.get_json()["error"] == "too_many_attempts"
    # Even correct password is blocked while lockout active
    assert client.post("/api/auth/login", json={"phone": "9000000000", "password": "vendorpass"}).status_code == 429
