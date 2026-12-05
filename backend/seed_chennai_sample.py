"""Non-destructive Chennai market sample seeder across MongoDB + Turso/SQLite.

Populates 4 realistic Chennai neighborhood vendor stalls with retail produce prices
matching Koyambedu/local retail benchmarks, bilingual metadata, catalog entries,
and recent daily stock records without disturbing any existing users or orders.

Usage:
  backend/venv/Scripts/python.exe backend/seed_chennai_sample.py
"""
from __future__ import annotations

from datetime import date, timedelta
import os
import sys
from typing import Any

from dotenv import load_dotenv
from werkzeug.security import generate_password_hash

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

load_dotenv()
load_dotenv(os.path.join(BACKEND_DIR, "..", ".env"))

import mongo_store  # noqa: E402
from app import _get_or_create_product, _sync_sql_user_mirror, app as flask_app  # noqa: E402
from models import DailyStock, Product, User, Vendor, VendorProduct, db  # noqa: E402

DEFAULT_SAMPLE_PASSWORD = os.environ.get("SAMPLE_VENDOR_PASSWORD", "Vendor@2026")

# 4 Chennai neighborhood sample vendors grounded in Koyambedu & retail market rates (INR)
CHENNAI_SAMPLE_VENDORS: list[dict[str, Any]] = [
    {
        "owner_name": "Senthil Nathan",
        "store_name": "Koyambedu Fresh Mart",
        "phone": "9840100001",
        "lat": 13.0694,
        "lng": 80.1948,
        "cart_qr_code": "CHN-KOY-01",
        "is_mobile": False,
        "opening_hours": "06:00-21:30",
        "category": "vegetable",
        "rating": 4.8,
        "upi_id": "koyambedufresh@okaxis",
        # (product_name, retail_price, wholesale_cost, today_stock, unit, category)
        "items": [
            ("Tomato", 40.0, 28.0, 45.0, "kg", "vegetable"),
            ("Onion", 58.0, 44.0, 60.0, "kg", "vegetable"),
            ("Small Onion", 85.0, 68.0, 20.0, "kg", "vegetable"),
            ("Potato", 36.0, 26.0, 50.0, "kg", "vegetable"),
            ("Carrot", 48.0, 36.0, 25.0, "kg", "vegetable"),
            ("Beans", 65.0, 50.0, 18.0, "kg", "vegetable"),
            ("Brinjal", 42.0, 30.0, 22.0, "kg", "vegetable"),
            ("Ladies Finger", 38.0, 28.0, 20.0, "kg", "vegetable"),
            ("Drumstick", 82.0, 62.0, 15.0, "kg", "vegetable"),
            ("Green Chilli", 68.0, 48.0, 10.0, "kg", "vegetable"),
            ("Raw Banana", 12.0, 8.0, 40.0, "piece", "vegetable"),
        ],
    },
    {
        "owner_name": "Lakshmi Narayanan",
        "store_name": "Mylapore Keerai & Greens Cart",
        "phone": "9840100002",
        "lat": 13.0339,
        "lng": 80.2697,
        "cart_qr_code": "CHN-MYL-02",
        "is_mobile": True,
        "opening_hours": "06:30-13:00",
        "category": "vegetable",
        "rating": 4.7,
        "upi_id": "mylaporegreens@okicici",
        "items": [
            ("Coriander", 15.0, 8.0, 60.0, "bunch", "vegetable"),
            ("Curry Leaves", 10.0, 5.0, 80.0, "bunch", "vegetable"),
            ("Mint", 15.0, 8.0, 50.0, "bunch", "vegetable"),
            ("Spinach", 20.0, 12.0, 40.0, "bunch", "vegetable"),
            ("Ginger", 155.0, 125.0, 12.0, "kg", "vegetable"),
            ("Garlic", 185.0, 150.0, 10.0, "kg", "vegetable"),
            ("Bitter Gourd", 50.0, 38.0, 16.0, "kg", "vegetable"),
            ("Cauliflower", 44.0, 30.0, 20.0, "piece", "vegetable"),
            ("Cabbage", 38.0, 25.0, 22.0, "kg", "vegetable"),
            ("Lemon", 5.0, 3.0, 100.0, "piece", "vegetable"),
        ],
    },
    {
        "owner_name": "Saravanan Pazhamudir",
        "store_name": "T. Nagar Fruit Paradise",
        "phone": "9840100003",
        "lat": 13.0418,
        "lng": 80.2341,
        "cart_qr_code": "CHN-TNG-03",
        "is_mobile": False,
        "opening_hours": "08:00-22:00",
        "category": "fruits",
        "rating": 4.9,
        "upi_id": "tnagarfruits@ybl",
        "items": [
            ("Banana", 60.0, 42.0, 35.0, "bunch", "fruits"),
            ("Apple", 175.0, 130.0, 25.0, "kg", "fruits"),
            ("Pomegranate", 150.0, 118.0, 20.0, "kg", "fruits"),
            ("Guava", 65.0, 46.0, 25.0, "kg", "fruits"),
            ("Grapes", 135.0, 100.0, 20.0, "kg", "fruits"),
            ("Watermelon", 28.0, 18.0, 55.0, "kg", "fruits"),
            ("Orange", 72.0, 52.0, 28.0, "kg", "fruits"),
            ("Papaya", 48.0, 32.0, 24.0, "kg", "fruits"),
            ("Coconut", 30.0, 22.0, 45.0, "piece", "fruits"),
            ("Tender Coconut", 45.0, 32.0, 40.0, "piece", "fruits"),
        ],
    },
    {
        "owner_name": "Deepa Krishnan",
        "store_name": "Velachery Daily Essentials & Veg",
        "phone": "9840100004",
        "lat": 12.9759,
        "lng": 80.2212,
        "cart_qr_code": "CHN-VEL-04",
        "is_mobile": True,
        "opening_hours": "07:00-22:00",
        "category": "other",
        "rating": 4.6,
        "upi_id": "velacheryfresh@okhdfcbank",
        "items": [
            ("Tomato", 42.0, 30.0, 30.0, "kg", "vegetable"),
            ("Onion", 60.0, 45.0, 35.0, "kg", "vegetable"),
            ("Potato", 38.0, 28.0, 30.0, "kg", "vegetable"),
            ("Eggs", 7.0, 5.8, 120.0, "piece", "essentials"),
            ("Milk", 54.0, 48.0, 30.0, "liter", "essentials"),
            ("Curd", 40.0, 33.0, 25.0, "pack", "essentials"),
            ("Paneer", 95.0, 78.0, 18.0, "pack", "essentials"),
            ("Raw Banana", 12.0, 8.0, 30.0, "piece", "vegetable"),
            ("Coconut", 32.0, 22.0, 30.0, "piece", "fruits"),
            ("Banana", 62.0, 44.0, 25.0, "bunch", "fruits"),
        ],
    },
]


def _ensure_vendor_account(spec: dict[str, Any]) -> tuple[Vendor, bool]:
    phone = spec["phone"]
    pw_hash = generate_password_hash(DEFAULT_SAMPLE_PASSWORD)
    use_mongo = mongo_store.is_enabled()

    if use_mongo:
        existing_user = mongo_store.get_user_by_phone(phone, role="vendor")
        if existing_user:
            profile_doc = mongo_store.get_vendor_by_user_id(int(existing_user["id"]))
            user_sql = _sync_sql_user_mirror(existing_user, profile_doc)
            db.session.commit()
            vendor = db.session.get(Vendor, user_sql.vendor_profile.id) if user_sql.vendor_profile else None
            if vendor is None and profile_doc:
                vendor = db.session.get(Vendor, int(profile_doc["id"]))
            return vendor, False

        user_doc, profile_doc = mongo_store.create_user_and_profile(
            owner_name=spec["owner_name"],
            store_name=spec["store_name"],
            phone=phone,
            password_hash=pw_hash,
            role="vendor",
            location_lat=spec["lat"],
            location_lng=spec["lng"],
            cart_qr_code=spec["cart_qr_code"],
        )
        updated_doc = mongo_store.update_vendor(
            int(profile_doc["id"]),
            {
                "available": True,
                "is_mobile": bool(spec["is_mobile"]),
                "opening_hours": spec["opening_hours"],
                "category": spec["category"],
                "rating": float(spec["rating"]),
                "upi_id": spec["upi_id"],
            },
        )
        _sync_sql_user_mirror(user_doc, updated_doc or profile_doc)
        vendor_sql = db.session.get(Vendor, int(profile_doc["id"]))
        if vendor_sql is not None:
            vendor_sql.rating = float(spec["rating"])
        db.session.commit()
        return vendor_sql, True

    existing = Vendor.query.filter_by(phone=phone).first()
    if existing:
        return existing, False

    user = User.query.filter_by(phone=phone, role="vendor").first()
    if user is None:
        user = User(
            name=spec["owner_name"],
            phone=phone,
            password_hash=pw_hash,
            role="vendor",
        )
        db.session.add(user)
        db.session.flush()

    vendor = Vendor(
        user_id=user.id,
        name=spec["store_name"],
        phone=phone,
        location_lat=spec["lat"],
        location_lng=spec["lng"],
        cart_qr_code=spec["cart_qr_code"],
        available=True,
        is_mobile=bool(spec["is_mobile"]),
        opening_hours=spec["opening_hours"],
        category=spec["category"],
        rating=float(spec["rating"]),
        upi_id=spec["upi_id"],
    )
    db.session.add(vendor)
    db.session.commit()
    return vendor, True


def seed_chennai_vendors(target_app=None, history_days: int = 5) -> dict[str, Any]:
    """Idempotently add 4 Chennai sample vendors, catalog listings, and recent daily stock."""
    target = target_app or flask_app
    summary: dict[str, Any] = {
        "vendors_created": 0,
        "vendors_existing": 0,
        "catalog_upserts": 0,
        "stock_entries_added": 0,
        "vendor_names": [],
    }
    today = date.today()

    with target.app_context():
        for spec in CHENNAI_SAMPLE_VENDORS:
            vendor, created = _ensure_vendor_account(spec)
            if created:
                summary["vendors_created"] += 1
            else:
                summary["vendors_existing"] += 1
            summary["vendor_names"].append({"id": vendor.id, "name": vendor.name, "phone": vendor.phone})

            for prod_name, price, cost, stock_qty, unit, category in spec["items"]:
                product, _ = _get_or_create_product(prod_name, unit=unit, category=category)
                vp = VendorProduct.query.filter_by(vendor_id=vendor.id, product_id=product.id).first()
                if vp is None:
                    vp = VendorProduct(
                        vendor_id=vendor.id,
                        product_id=product.id,
                        price=price,
                        stock=stock_qty,
                        available=True,
                    )
                    db.session.add(vp)
                    summary["catalog_upserts"] += 1

                for offset in range(history_days):
                    d = today - timedelta(days=offset)
                    exists = DailyStock.query.filter_by(
                        vendor_id=vendor.id,
                        product_id=product.id,
                        stock_date=d,
                    ).first()
                    if exists is None:
                        sold = 0.0 if offset == 0 else round(stock_qty * (0.72 + (offset % 3) * 0.08), 1)
                        db.session.add(
                            DailyStock(
                                vendor_id=vendor.id,
                                product_id=product.id,
                                stock_date=d,
                                purchased_qty=stock_qty,
                                unit_cost=cost,
                                sold_qty=sold,
                                unit_price=price,
                            )
                        )
                        summary["stock_entries_added"] += 1

            db.session.commit()

    return summary


if __name__ == "__main__":
    result = seed_chennai_vendors(flask_app)
    print("Chennai sample seeding complete:", result)
