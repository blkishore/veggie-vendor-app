import httpx

import market_prices
import produce_images
from chat_parser import parse_customer_order_message, parse_vendor_catalog_message
from product_matcher import ProductMatcher


def test_dozen_eggs_and_raw_banana_count_parsing():
    items, _, _ = parse_vendor_catalog_message("eggs 1 dozen, raw banana 6 piece", [])
    assert len(items) == 2
    assert items[0]["name"] == "Eggs"
    assert items[0]["stock"] == 12.0
    assert items[0]["unit"] == "piece"
    assert items[1]["name"] == "Raw Banana"
    assert items[1]["stock"] == 6.0
    assert items[1]["unit"] == "piece"

    rate_items, _, _ = parse_vendor_catalog_message("onion 40/kg 10kg, apple 180 per kg 5kg", [])
    assert len(rate_items) == 2
    assert rate_items[0]["name"] == "Onion"
    assert rate_items[0]["price"] == 40.0
    assert rate_items[0]["stock"] == 10.0
    assert rate_items[0]["unit"] == "kg"
    assert rate_items[1]["name"] == "Apple"
    assert rate_items[1]["price"] == 180.0
    assert rate_items[1]["stock"] == 5.0
    assert rate_items[1]["unit"] == "kg"

    matcher = ProductMatcher([
        {"id": 1, "name": "Tomato", "unit": "kg", "common_spellings": "thakkali"},
        {"id": 2, "name": "Eggs", "unit": "piece", "common_spellings": "muttai,egg"},
    ])
    parsed = matcher.parse_list("thakkali 500g, muttai 1 dozen")
    assert parsed[0]["quantity_hint"] == 0.5
    assert parsed[0]["unit_hint"] == "kg"
    assert parsed[1]["quantity_hint"] == 12.0
    assert parsed[1]["unit_hint"] == "piece"


def test_customer_chat_dozen_and_count_items():
    catalog = [
        {"product_id": 10, "product_name": "Raw Banana", "unit": "piece", "price": 12.0, "stock": 30, "available": True},
        {"product_id": 11, "product_name": "Eggs", "unit": "piece", "price": 7.0, "stock": 60, "available": True},
    ]
    products = [
        {"id": 10, "name": "Raw Banana", "unit": "piece", "common_spellings": "vazhaikkai,raw banana"},
        {"id": 11, "name": "Eggs", "unit": "piece", "common_spellings": "egg,eggs,muttai"},
    ]
    res = parse_customer_order_message("muttai 1 dozen, vazhaikkai 4 piece", catalog, products)
    assert len(res["matched_items"]) == 2
    assert res["matched_items"][0]["quantity"] == 12.0
    assert res["matched_items"][0]["unit"] == "piece"
    assert res["matched_items"][1]["quantity"] == 4.0
    assert res["matched_items"][1]["unit"] == "piece"


def test_market_prices_live_and_baseline_and_endpoint(client, seeded, monkeypatch):
    market_prices._PRICE_CACHE.clear()
    transport = httpx.MockTransport(
        lambda _req: httpx.Response(200, text="<html>Tomato retail rate ₹48 per kg in Chennai today</html>")
    )
    live = market_prices.fetch_market_price(
        "Tomato",
        unit="kg",
        allow_live_web=True,
        client_factory=lambda **kw: httpx.Client(transport=transport, **kw),
    )
    assert live["price"] == 48.0
    assert live["source"] == "live_web"

    resp = client.get("/api/market-prices?name=Eggs&unit=piece")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["price"] == 7.0
    assert data["unit"] == "piece"

    # Vendor chat without price auto-fills suggested market price cleanly
    login_resp = client.post("/api/auth/login", json={"phone": "9000000000", "password": "vendorpass"})
    token = login_resp.get_json()["token"]
    chat_resp = client.post(
        f"/api/vendors/{seeded['vendor_id']}/chat-catalog",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "raw banana 10 piece, eggs 1 dozen", "apply": True},
    )
    assert chat_resp.status_code == 201
    listings = chat_resp.get_json()["items"]
    assert len(listings) == 2
    assert listings[0]["price"] > 0
    assert listings[0]["unit"] == "piece"


def test_produce_image_lookup_svg_fallback_and_endpoints(client, seeded):
    produce_images._IMAGE_CACHE.clear()
    transport = httpx.MockTransport(
        lambda req: httpx.Response(
            200,
            json={
                "title": "Onion",
                "thumbnail": {
                    "source": "https://thumb.wikimedia.org/wikipedia/commons/thumb/a/a2/Mixed_onions.jpg/330px-Mixed_onions.jpg"
                },
            },
        )
    )
    live = produce_images.fetch_produce_image_url(
        "vengayam",
        allow_live_web=True,
        use_ai=False,
        client_factory=lambda **kw: httpx.Client(transport=transport, **kw),
    )
    assert live["name"] == "Onion"
    assert live["source"] == "live_web"
    assert live["image_url"].startswith("https://thumb.wikimedia.org/")

    offline = produce_images.fetch_produce_image_url(
        "Dragon Leaf <Test>",
        category="vegetable",
        allow_live_web=False,
        use_ai=False,
    )
    assert offline["source"] == "svg_fallback"
    assert offline["image_url"] is None
    assert offline["default_image_url"].startswith("/api/produce-image?")

    svg_resp = client.get("/api/produce-image?name=Onion&category=vegetable")
    assert svg_resp.status_code == 200
    assert svg_resp.mimetype == "image/svg+xml"
    body = svg_resp.get_data(as_text=True)
    assert "<svg" in body and "Onion" in body

    lookup_resp = client.get("/api/produce-images/lookup?name=Onion&category=vegetable")
    assert lookup_resp.status_code == 200
    lookup_json = lookup_resp.get_json()
    assert lookup_json["name"] == "Onion"
    assert lookup_json["svg_fallback_url"].endswith("&format=svg")

    # Listing added without custom image must expose default_image_url & effective_image_url
    login_resp = client.post("/api/auth/login", json={"phone": "9000000000", "password": "vendorpass"})
    token = login_resp.get_json()["token"]
    post_resp = client.post(
        f"/api/vendors/{seeded['vendor_id']}/catalog",
        headers={"Authorization": f"Bearer {token}"},
        json={"product_id": seeded["product_id"], "price": 40.0, "stock": 12.0},
    )
    assert post_resp.status_code in (200, 201)

    catalog_resp = client.get(f"/api/vendors/{seeded['vendor_id']}/catalog")
    assert catalog_resp.status_code == 200
    catalog = catalog_resp.get_json()
    assert len(catalog) == 1
    assert catalog[0]["default_image_url"].startswith("/api/produce-image?")
    assert catalog[0]["effective_image_url"] == catalog[0]["default_image_url"]

