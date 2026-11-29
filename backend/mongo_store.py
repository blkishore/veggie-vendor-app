"""MongoDB store for customer, vendor, and user account/profile details.

When MONGODB_URI is configured (outside of unit tests), MongoDB serves as the
primary store for `users`, `buyers` (customers), and `vendors`, while Turso /
SQLAlchemy handles all selling, buying, daily stock, profit/loss, orders,
demand requests, and transactions.
"""
from __future__ import annotations

from datetime import datetime, timezone
import os
import threading
from typing import Any

from flask import has_app_context, current_app
from pymongo import MongoClient, ReturnDocument
from pymongo.errors import DuplicateKeyError

_CLIENT_LOCK = threading.Lock()
_CLIENT_STATE: dict[str, Any] = {
    "uri": None,
    "db_name": None,
    "client": None,
    "indexes_ready": False,
}


def is_enabled() -> bool:
    """Return True when MONGODB_URI is configured and app is not in test mode."""
    uri = os.environ.get("MONGODB_URI", "").strip()
    if not uri:
        return False
    db_url = os.environ.get("DATABASE_URL", "").strip()
    if db_url == "sqlite:///:memory:":
        return False
    if has_app_context() and current_app.config.get("TESTING"):
        return False
    return True


def _ensure_indexes_on_db(mdb) -> dict[str, list[str]]:
    """Drop legacy phone_1 index if present and ensure required unique indexes."""
    try:
        mdb.users.drop_index("phone_1")
    except Exception:
        pass
    mdb.users.create_index([("phone", 1), ("role", 1)], unique=True)
    mdb.vendors.create_index("phone", unique=True)
    mdb.vendors.create_index("user_id", unique=True)
    mdb.buyers.create_index("phone", unique=True)
    mdb.buyers.create_index("user_id", unique=True)
    return {
        col: sorted(mdb[col].index_information().keys())
        for col in ("users", "vendors", "buyers")
    }


def _get_db():
    uri = os.environ.get("MONGODB_URI", "").strip()
    if not uri:
        raise RuntimeError("MONGODB_URI is not configured")
    db_name = os.environ.get("MONGODB_DB", "veggie_vendor").strip() or "veggie_vendor"

    with _CLIENT_LOCK:
        if (
            _CLIENT_STATE["client"] is None
            or _CLIENT_STATE["uri"] != uri
            or _CLIENT_STATE["db_name"] != db_name
        ):
            client = MongoClient(uri, serverSelectionTimeoutMS=10000)
            _CLIENT_STATE.update(
                {
                    "uri": uri,
                    "db_name": db_name,
                    "client": client,
                    "indexes_ready": False,
                }
            )
        mdb = _CLIENT_STATE["client"][db_name]
        if not _CLIENT_STATE["indexes_ready"]:
            _ensure_indexes_on_db(mdb)
            _CLIENT_STATE["indexes_ready"] = True
        return mdb


def ensure_indexes(force: bool = False) -> dict[str, list[str]]:
    """Ensure all MongoDB indexes exist (re-checking when force=True)."""
    if force:
        with _CLIENT_LOCK:
            _CLIENT_STATE["indexes_ready"] = False
    mdb = _get_db()
    return {
        col: sorted(mdb[col].index_information().keys())
        for col in ("users", "vendors", "buyers")
    }


def _ensure_counter_floor(mdb, counter_name: str, min_val: int) -> None:
    if min_val <= 0:
        return
    doc = mdb.counters.find_one({"_id": counter_name})
    current = int(doc["seq"]) if doc and "seq" in doc else 0
    if current < min_val:
        mdb.counters.update_one(
            {"_id": counter_name},
            {"$max": {"seq": min_val}},
            upsert=True,
        )


def _next_id(mdb, counter_name: str, collection_name: str) -> int:
    top = mdb[collection_name].find_one(sort=[("_id", -1)], projection={"_id": 1})
    floor = int(top["_id"]) if top and isinstance(top.get("_id"), int) else 0
    _ensure_counter_floor(mdb, counter_name, floor)
    res = mdb.counters.find_one_and_update(
        {"_id": counter_name},
        {"$inc": {"seq": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return int(res["seq"])


def user_doc_to_dict(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": int(doc["id"]),
        "name": doc["name"],
        "phone": doc["phone"],
        "role": doc["role"],
    }


def vendor_doc_to_dict(doc: dict[str, Any]) -> dict[str, Any]:
    rating = doc.get("rating")
    return {
        "id": int(doc["id"]),
        "user_id": doc.get("user_id"),
        "name": doc["name"],
        "phone": doc["phone"],
        "cart_qr_code": doc.get("cart_qr_code"),
        "location_lat": doc.get("location_lat"),
        "location_lng": doc.get("location_lng"),
        "available": bool(doc.get("available", True)),
        "is_mobile": bool(doc.get("is_mobile", False)),
        "opening_hours": doc.get("opening_hours", "09:00-21:00"),
        "category": doc.get("category", "vegetable"),
        "rating": float(rating) if rating is not None else None,
        "profile_photo": doc.get("profile_photo"),
        "trust_score": doc.get("trust_score", 5.0),
        "timezone": doc.get("timezone", "Asia/Kolkata"),
        "upi_id": doc.get("upi_id"),
        "payment_qr_url": doc.get("payment_qr_url"),
    }


def buyer_doc_to_dict(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": int(doc["id"]),
        "user_id": doc.get("user_id"),
        "name": doc["name"],
        "phone": doc["phone"],
        "preferred_vendor_id": doc.get("preferred_vendor_id"),
    }


def get_user_by_phone(phone: str, role: str | None = None) -> dict[str, Any] | None:
    query: dict[str, Any] = {"phone": phone}
    if role:
        query["role"] = role
    return _get_db().users.find_one(query)


def get_users_by_phone(phone: str) -> list[dict[str, Any]]:
    return list(_get_db().users.find({"phone": phone}))


def get_user_by_id(user_id: int) -> dict[str, Any] | None:
    return _get_db().users.find_one({"id": int(user_id)})


def get_vendor(vendor_id: int) -> dict[str, Any] | None:
    return _get_db().vendors.find_one({"id": int(vendor_id)})


def get_vendor_by_user_id(user_id: int) -> dict[str, Any] | None:
    return _get_db().vendors.find_one({"user_id": int(user_id)})


def get_buyer_by_user_id(user_id: int) -> dict[str, Any] | None:
    return _get_db().buyers.find_one({"user_id": int(user_id)})


def list_vendors() -> list[dict[str, Any]]:
    return list(_get_db().vendors.find().sort("id", 1))


def list_buyers() -> list[dict[str, Any]]:
    return list(_get_db().buyers.find().sort("id", 1))


def create_user_and_profile(
    *,
    owner_name: str,
    store_name: str,
    phone: str,
    password_hash: str,
    role: str,
    preferred_vendor_id: int | None = None,
    location_lat: float | None = None,
    location_lng: float | None = None,
    cart_qr_code: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Insert a new user and matching vendor/buyer document in MongoDB."""
    mdb = _get_db()
    now = datetime.now(timezone.utc)
    user_id = _next_id(mdb, "users", "users")
    user_doc = {
        "_id": user_id,
        "id": user_id,
        "name": owner_name,
        "phone": phone,
        "password_hash": password_hash,
        "role": role,
        "created_at": now,
    }
    try:
        mdb.users.insert_one(user_doc)
    except DuplicateKeyError as exc:
        raise ValueError("phone already registered") from exc

    try:
        if role == "vendor":
            vendor_id = _next_id(mdb, "vendors", "vendors")
            profile_doc = {
                "_id": vendor_id,
                "id": vendor_id,
                "user_id": user_id,
                "name": store_name,
                "phone": phone,
                "location_lat": location_lat,
                "location_lng": location_lng,
                "cart_qr_code": cart_qr_code,
                "available": True,
                "is_mobile": False,
                "opening_hours": "09:00-21:00",
                "category": "vegetable",
                "rating": 5.0,
                "profile_photo": None,
                "trust_score": 5.0,
                "timezone": "Asia/Kolkata",
                "upi_id": None,
                "payment_qr_url": None,
                "created_at": now,
            }
            mdb.vendors.insert_one(profile_doc)
        else:
            buyer_id = _next_id(mdb, "buyers", "buyers")
            profile_doc = {
                "_id": buyer_id,
                "id": buyer_id,
                "user_id": user_id,
                "name": owner_name,
                "phone": phone,
                "preferred_vendor_id": preferred_vendor_id,
                "created_at": now,
            }
            mdb.buyers.insert_one(profile_doc)
    except Exception:
        mdb.users.delete_one({"_id": user_id})
        raise

    return user_doc, profile_doc


def delete_user_and_profile(user_id: int, role: str) -> None:
    """Rollback helper when SQL mirror sync fails."""
    mdb = _get_db()
    mdb.users.delete_one({"_id": int(user_id)})
    if role == "vendor":
        mdb.vendors.delete_one({"user_id": int(user_id)})
    else:
        mdb.buyers.delete_one({"user_id": int(user_id)})


def update_vendor(vendor_id: int, updates: dict[str, Any]) -> dict[str, Any] | None:
    """Update vendor profile fields in MongoDB and return the updated document."""
    if not updates:
        return get_vendor(vendor_id)
    return _get_db().vendors.find_one_and_update(
        {"id": int(vendor_id)},
        {"$set": updates},
        return_document=ReturnDocument.AFTER,
    )


def update_user_password(user_id: int, password_hash: str) -> dict[str, Any] | None:
    """Update a user's hashed password in MongoDB and return the updated document."""
    return _get_db().users.find_one_and_update(
        {"id": int(user_id)},
        {"$set": {"password_hash": password_hash}},
        return_document=ReturnDocument.AFTER,
    )


def sync_from_sql_records(users: list[Any], vendors: list[Any], buyers: list[Any]) -> dict[str, int]:
    """Idempotently seed/sync existing SQL users, vendors, and buyers into MongoDB."""
    mdb = _get_db()
    inserted = {"users": 0, "vendors": 0, "buyers": 0}

    max_uid = 0
    for u in users:
        max_uid = max(max_uid, int(u.id))
        res = mdb.users.update_one(
            {"_id": int(u.id)},
            {
                "$setOnInsert": {
                    "_id": int(u.id),
                    "id": int(u.id),
                    "name": u.name,
                    "phone": u.phone,
                    "password_hash": u.password_hash,
                    "role": u.role,
                    "created_at": u.created_at or datetime.now(timezone.utc),
                }
            },
            upsert=True,
        )
        if res.upserted_id is not None:
            inserted["users"] += 1
    _ensure_counter_floor(mdb, "users", max_uid)

    max_vid = 0
    for v in vendors:
        max_vid = max(max_vid, int(v.id))
        res = mdb.vendors.update_one(
            {"_id": int(v.id)},
            {
                "$setOnInsert": {
                    "_id": int(v.id),
                    "id": int(v.id),
                    "user_id": v.user_id,
                    "name": v.name,
                    "phone": v.phone,
                    "location_lat": v.location_lat,
                    "location_lng": v.location_lng,
                    "cart_qr_code": v.cart_qr_code,
                    "available": bool(v.available),
                    "is_mobile": bool(v.is_mobile),
                    "opening_hours": v.opening_hours,
                    "category": v.category,
                    "rating": v.rating,
                    "profile_photo": v.profile_photo,
                    "trust_score": v.trust_score,
                    "timezone": v.timezone,
                    "upi_id": v.upi_id,
                    "payment_qr_url": getattr(v, "payment_qr_url", None),
                    "created_at": v.created_at or datetime.now(timezone.utc),
                }
            },
            upsert=True,
        )
        if res.upserted_id is not None:
            inserted["vendors"] += 1
    _ensure_counter_floor(mdb, "vendors", max_vid)

    max_bid = 0
    for b in buyers:
        max_bid = max(max_bid, int(b.id))
        res = mdb.buyers.update_one(
            {"_id": int(b.id)},
            {
                "$setOnInsert": {
                    "_id": int(b.id),
                    "id": int(b.id),
                    "user_id": b.user_id,
                    "name": b.name,
                    "phone": b.phone,
                    "preferred_vendor_id": b.preferred_vendor_id,
                    "created_at": b.created_at or datetime.now(timezone.utc),
                }
            },
            upsert=True,
        )
        if res.upserted_id is not None:
            inserted["buyers"] += 1
    _ensure_counter_floor(mdb, "buyers", max_bid)

    return inserted


def ping() -> bool:
    """Return True if MongoDB responds to ping."""
    try:
        _get_db().client.admin.command("ping")
        return True
    except Exception:
        return False


def get_status() -> dict[str, Any]:
    """Return connection health, collection counts, and index names (no credentials)."""
    if not is_enabled():
        return {"enabled": False}
    db_name = os.environ.get("MONGODB_DB", "veggie_vendor").strip() or "veggie_vendor"
    try:
        mdb = _get_db()
        mdb.client.admin.command("ping")
        counts = {
            col: mdb[col].count_documents({})
            for col in ("users", "vendors", "buyers", "counters")
        }
        indexes = {
            col: sorted(mdb[col].index_information().keys())
            for col in ("users", "vendors", "buyers")
        }
        return {
            "enabled": True,
            "connected": True,
            "database": db_name,
            "counts": counts,
            "indexes": indexes,
        }
    except Exception as exc:
        return {
            "enabled": True,
            "connected": False,
            "database": db_name,
            "error": str(exc),
        }


def delete_accounts_by_phone(phone: str, role: str | None = None) -> dict[str, Any]:
    """Delete matching user and profile documents by phone (optionally scoped to role)."""
    clean_phone = (phone or "").strip()
    clean_role = (role or "").strip().lower() or None
    if not clean_phone:
        raise ValueError("phone is required")
    mdb = _get_db()

    user_filter: dict[str, Any] = {"phone": clean_phone}
    if clean_role:
        user_filter["role"] = clean_role
    matched_users = list(mdb.users.find(user_filter, {"id": 1, "role": 1}))
    user_ids = [int(u["id"]) for u in matched_users if u.get("id") is not None]

    vendor_ids: list[int] = []
    buyer_ids: list[int] = []
    deleted = {"users": 0, "vendors": 0, "buyers": 0}

    if clean_role in (None, "vendor"):
        v_query: dict[str, Any] = (
            {"$or": [{"phone": clean_phone}, {"user_id": {"$in": user_ids}}]}
            if user_ids
            else {"phone": clean_phone}
        )
        vendor_docs = list(mdb.vendors.find(v_query, {"id": 1}))
        vendor_ids = [int(v["id"]) for v in vendor_docs if v.get("id") is not None]
        if vendor_ids:
            mdb.buyers.update_many(
                {"preferred_vendor_id": {"$in": vendor_ids}},
                {"$set": {"preferred_vendor_id": None}},
            )
        deleted["vendors"] = int(mdb.vendors.delete_many(v_query).deleted_count)

    if clean_role in (None, "customer"):
        b_query: dict[str, Any] = (
            {"$or": [{"phone": clean_phone}, {"user_id": {"$in": user_ids}}]}
            if user_ids
            else {"phone": clean_phone}
        )
        buyer_docs = list(mdb.buyers.find(b_query, {"id": 1}))
        buyer_ids = [int(b["id"]) for b in buyer_docs if b.get("id") is not None]
        deleted["buyers"] = int(mdb.buyers.delete_many(b_query).deleted_count)

    deleted["users"] = int(mdb.users.delete_many(user_filter).deleted_count)
    return {
        "deleted": deleted,
        "user_ids": user_ids,
        "vendor_ids": vendor_ids,
        "buyer_ids": buyer_ids,
    }


def reset_all_accounts() -> dict[str, int]:
    """Delete all user, vendor, buyer, and counter documents from MongoDB."""
    mdb = _get_db()
    return {
        "users": int(mdb.users.delete_many({}).deleted_count),
        "vendors": int(mdb.vendors.delete_many({}).deleted_count),
        "buyers": int(mdb.buyers.delete_many({}).deleted_count),
        "counters": int(mdb.counters.delete_many({}).deleted_count),
    }
