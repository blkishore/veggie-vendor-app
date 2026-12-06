import json
import logging
import os
import secrets
import sys
import time
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import load_dotenv
from flask import Flask, Response, g, jsonify, redirect, request, send_from_directory, stream_with_context
from flask_cors import CORS
from flasgger import Swagger
from functools import wraps
from markupsafe import escape
from sqlalchemy.exc import IntegrityError
from sqlalchemy.pool import NullPool
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename
import jwt

from models import (
    db, User, Vendor, Buyer, Product, DailyStock, DemandRequest,
    Transaction, CreditEntry, Order, OrderItem, OrderEvent, VendorProduct, VendorPhoto, KnowledgeChunk,
    DeviceToken, NotificationMessage, PasswordResetCode, SupportFeedback,
)
from security import (
    check_rate_limit,
    clear_login_failures,
    detect_audio_magic_mime,
    detect_image_magic_mime,
    get_client_ip,
    is_login_locked,
    record_login_failure,
    validate_password_strength,
)
from anomaly_detector import backtest_forecaster, detect_vendor_anomalies
from chat_parser import parse_customer_order_message, parse_vendor_catalog_message
from demand_prediction import build_procurement_list
from eval_harness import run_evaluation_suite
from fcm_push import is_fcm_configured, send_push_to_tokens
from langgraph_agent import resume_copilot, run_copilot
from messaging import (
    build_public_url,
    build_whatsapp_share_url,
    dispatch_message,
    format_branded_alert_text,
    format_order_items_summary,
    get_brand_name,
    get_messaging_channels_status,
    get_whatsapp_activate_url,
    parse_meta_signed_request,
    send_whatsapp_text_reply,
    verify_whatsapp_webhook_signature,
)
from product_matcher import ProductMatcher
from product_translator import translate_product_metadata
from produce_images import build_produce_svg, fetch_produce_image_url
from qr_svg import render_qr_svg
from storage import delete_photo_file, get_photo_bytes, get_storage_status, save_photo_bytes
from vision_scanner import is_vision_enabled, scan_produce_or_bill_image
from voice_transcribe import is_groq_whisper_enabled, transcribe_audio_bytes
from app_version import get_app_version_info, get_repo_version
from market_prices import fetch_market_price
import mongo_store
import turso_dbapi

load_dotenv()
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env"))

app = Flask(__name__)
_raw_origins = os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")
allowed_origins = [v.strip().rstrip("/") for v in _raw_origins if v.strip()]
if "*" not in allowed_origins:
    for _native_origin in ("https://localhost", "capacitor://localhost", "http://localhost", "http://localhost:5173"):
        if _native_origin not in allowed_origins:
            allowed_origins.append(_native_origin)
CORS(
    app,
    resources={
        r"/api/*": {
            "origins": allowed_origins,
            "allow_headers": ["Content-Type", "Authorization"],
            "methods": ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        }
    },
)

app.config["SWAGGER"] = {
    "title": "Veggie Vendor Assistant API",
    "uiversion": 3,
    "specs_route": "/api/docs/",  # Swagger UI lives here
}
swagger = Swagger(app)

# Default to SQLite for zero-setup local dev.
# Supports PostgreSQL (postgresql+psycopg2://...) and Turso (libsql://... + TURSO_AUTH_TOKEN).
_raw_db_url = os.environ.get("DATABASE_URL", "sqlite:///veggie_app.db")
if turso_dbapi.is_turso_url(_raw_db_url):
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite://"
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
        "module": turso_dbapi,
        "poolclass": NullPool,
        "connect_args": {
            "url": _raw_db_url,
            "auth_token": os.environ.get("TURSO_AUTH_TOKEN", ""),
        },
    }
else:
    app.config["SQLALCHEMY_DATABASE_URI"] = _raw_db_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["UPLOAD_FOLDER"] = os.environ.get(
    "UPLOAD_DIR", os.path.join(app.instance_path, "uploads")
)
ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024
app.config["JWT_SECRET_KEY"] = os.environ.get("JWT_SECRET_KEY")

if not app.config["JWT_SECRET_KEY"]:
    if os.environ.get("FLASK_ENV") == "development" or __name__ == "__main__":
        app.config["JWT_SECRET_KEY"] = secrets.token_urlsafe(32)
        app.logger.warning(
            "JWT_SECRET_KEY is not set; using a temporary key for local development. "
            "Set a persistent secret to keep sessions across restarts."
        )
    else:
        raise RuntimeError(
            "JWT_SECRET_KEY must be configured in the environment or a .env file"
        )

db.init_app(app)

_LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").strip().upper()
if not logging.getLogger().handlers:
    logging.basicConfig(
        stream=sys.stdout,
        level=getattr(logging, _LOG_LEVEL, logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
app.logger.setLevel(getattr(logging, _LOG_LEVEL, logging.INFO))
app.logger.info("CORS allowed origins: %s", allowed_origins)


@app.before_request
def _log_request_start():
    g._req_started_at = time.perf_counter()


@app.after_request
def _log_request_end(response):
    started = getattr(g, "_req_started_at", None)
    elapsed_ms = round((time.perf_counter() - started) * 1000, 1) if started is not None else -1
    user = getattr(g, "current_user", None)
    actor = f"user={user.id}({user.role})" if user is not None else "anon"
    detail = ""
    if response.status_code >= 400 and response.is_json and not response.direct_passthrough:
        payload = response.get_json(silent=True) or {}
        if isinstance(payload, dict):
            err = payload.get("error") or ""
            msg = payload.get("message") or ""
            detail = f" error={err!r}" + (f" message={msg!r}" if msg else "")
    level = logging.WARNING if response.status_code >= 400 else logging.INFO
    if request.path.startswith("/api/") and "Cache-Control" not in response.headers:
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    app.logger.log(
        level,
        "%s %s -> %s (%.1fms) [%s]%s",
        request.method,
        request.path,
        response.status_code,
        elapsed_ms,
        actor,
        detail,
    )
    return response


@app.errorhandler(Exception)
def _log_unhandled_exception(exc):
    from werkzeug.exceptions import HTTPException

    if isinstance(exc, HTTPException):
        return exc
    app.logger.exception("Unhandled error on %s %s", request.method, request.path)
    return jsonify({"error": "internal_server_error"}), 500


def _sync_sql_user_mirror(user_doc: dict, profile_doc: dict | None = None) -> User:
    """Ensure a lightweight SQL mirror row exists in Turso/SQLite for foreign keys."""
    uid = int(user_doc["id"])
    user = db.session.get(User, uid)
    if user is None:
        user = User(
            id=uid,
            name=user_doc["name"],
            phone=user_doc["phone"],
            password_hash=user_doc["password_hash"],
            role=user_doc["role"],
        )
        db.session.add(user)
    else:
        user.name = user_doc["name"]
        user.phone = user_doc["phone"]
        user.password_hash = user_doc["password_hash"]
        user.role = user_doc["role"]

    if profile_doc is not None:
        pid = int(profile_doc["id"])
        if user_doc["role"] == "vendor":
            vendor = db.session.get(Vendor, pid)
            if vendor is None:
                vendor = Vendor(id=pid, user_id=uid, name=profile_doc["name"], phone=profile_doc["phone"])
                db.session.add(vendor)
            vendor.user_id = uid
            vendor.name = profile_doc["name"]
            vendor.phone = profile_doc["phone"]
            vendor.location_lat = profile_doc.get("location_lat")
            vendor.location_lng = profile_doc.get("location_lng")
            vendor.cart_qr_code = profile_doc.get("cart_qr_code")
            vendor.available = bool(profile_doc.get("available", True))
            vendor.is_mobile = bool(profile_doc.get("is_mobile", False))
            vendor.opening_hours = profile_doc.get("opening_hours", "09:00-21:00")
            vendor.category = profile_doc.get("category", "vegetable")
            vendor.upi_id = profile_doc.get("upi_id")
            vendor.payment_qr_url = profile_doc.get("payment_qr_url")
        else:
            buyer = db.session.get(Buyer, pid)
            if buyer is None:
                buyer = Buyer(id=pid, user_id=uid, name=profile_doc["name"], phone=profile_doc["phone"])
                db.session.add(buyer)
            buyer.user_id = uid
            buyer.name = profile_doc["name"]
            buyer.phone = profile_doc["phone"]
            buyer.preferred_vendor_id = profile_doc.get("preferred_vendor_id")

    db.session.commit()
    return user


# Do not auto-create or seed the database at import time.
# This allows tests and production to configure the app before the
# database engine is initialized.

@app.get("/")
def home():
    return jsonify(
        {
            "message": "Veggie Vendor Assistant API",
            "docs_url": "/api/docs/",
            "health_url": "/api/health",
        }
    )


@app.errorhandler(404)
def handle_not_found(_error):
    return jsonify(
        {
            "error": "route_not_found",
            "message": "The requested URL was not found on the server.",
        }
    ), 404


def parse_date(value: str | None) -> date:
    if not value:
        return date.today()
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError("date must be in YYYY-MM-DD format") from exc


def vendor_local_date(vendor: Vendor | None) -> date:
    tz_name = getattr(vendor, "timezone", None) or "Asia/Kolkata"
    try:
        return datetime.now(ZoneInfo(tz_name)).date()
    except ZoneInfoNotFoundError:
        return date.today()


def parse_non_negative_number(value, field_name: str):
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field_name} must be a number")
    if number < 0:
        raise ValueError(f"{field_name} must be zero or greater")
    return number


def parse_positive_number(value, field_name: str):
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field_name} must be a number")
    if number <= 0:
        raise ValueError(f"{field_name} must be greater than zero")
    return number


def parse_int(value, field_name: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be an integer")
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field_name} must be an integer")


def validate_opening_hours(value: str) -> str:
    if not isinstance(value, str) or "-" not in value:
        raise ValueError("opening_hours must be in HH:MM-HH:MM format")
    start_s, end_s = [part.strip() for part in value.split("-", 1)]
    for part in (start_s, end_s):
        pieces = part.split(":")
        if len(pieces) != 2:
            raise ValueError("opening_hours must be in HH:MM-HH:MM format")
        try:
            hour, minute = int(pieces[0]), int(pieces[1])
        except ValueError as exc:
            raise ValueError("opening_hours must be in HH:MM-HH:MM format") from exc
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ValueError("opening_hours must contain valid 24-hour times")
    return f"{start_s}-{end_s}"


def paginate_query(query):
    """Return all items as a list unless ?page= is explicitly passed."""
    page_raw = request.args.get("page")
    if page_raw is None:
        return [item.to_dict() for item in query.all()], None
    try:
        page = parse_int(page_raw, "page")
        per_page = parse_int(request.args.get("per_page", 20), "per_page")
    except ValueError as exc:
        return None, (jsonify({"error": str(exc)}), 400)
    if page < 1 or per_page < 1 or per_page > 100:
        return None, (jsonify({"error": "page must be >= 1 and per_page between 1 and 100"}), 400)
    total = query.count()
    items = query.offset((page - 1) * per_page).limit(per_page).all()
    pages = max((total + per_page - 1) // per_page, 1)
    return {
        "items": [item.to_dict() for item in items],
        "total": total,
        "page": page,
        "per_page": per_page,
        "pages": pages,
    }, None


def get_bearer_token() -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header.split(" ", 1)[1].strip()
    return None


def _notify_user(
    user_id: int | None,
    *,
    role: str,
    category: str,
    title: str,
    body: str,
    order_id: int | None = None,
    vendor_id: int | None = None,
    metadata: dict | None = None,
    phone: str | None = None,
    vendor_name: str | None = None,
    tracking_code: str | None = None,
    tracking_url: str | None = None,
) -> dict | None:
    """Persist an in-app message and send FCM push / optional WhatsApp & SMS alerts."""
    try:
        return dispatch_message(
            user_id,
            role=role,
            category=category,
            title=title,
            body=body,
            order_id=order_id,
            vendor_id=vendor_id,
            metadata=metadata,
            phone=phone,
            vendor_name=vendor_name,
            tracking_code=tracking_code,
            tracking_url=tracking_url,
            push_fn=send_push_to_tokens,
            push_enabled_fn=is_fcm_configured,
        )
    except Exception as exc:
        app.logger.debug("Notification dispatch skipped: %s", exc)
        return None


def _get_vendor_follower_targets(vendor_id: int) -> list[tuple[int, str | None]]:
    """Return unique (user_id, phone) tuples for customers subscribed to or ordering from this vendor."""
    targets: dict[int, str | None] = {}
    for buyer in Buyer.query.filter(Buyer.preferred_vendor_id == vendor_id, Buyer.user_id.isnot(None)).all():
        targets[int(buyer.user_id)] = buyer.phone
    buyer_ids = {
        row[0]
        for row in db.session.query(Order.buyer_id)
        .filter(Order.vendor_id == vendor_id, Order.buyer_id.isnot(None))
        .distinct()
        .all()
    }
    buyer_ids.update(
        row[0]
        for row in db.session.query(DemandRequest.buyer_id)
        .filter(DemandRequest.vendor_id == vendor_id, DemandRequest.buyer_id.isnot(None))
        .distinct()
        .all()
    )
    if buyer_ids:
        for buyer in Buyer.query.filter(Buyer.id.in_(buyer_ids), Buyer.user_id.isnot(None)).all():
            targets.setdefault(int(buyer.user_id), buyer.phone)
    return list(targets.items())


def _notify_vendor_and_followers(
    vendor: Vendor | None,
    *,
    category: str,
    title: str,
    vendor_body: str,
    customer_body: str,
    metadata: dict | None = None,
) -> None:
    """Broadcast a store/catalog/stock update (in-app + FCM push) to both vendor and follower customers."""
    if vendor is None:
        return
    if vendor.user_id:
        _notify_user(
            vendor.user_id,
            role="vendor",
            category=category,
            title=title,
            body=vendor_body,
            vendor_id=vendor.id,
            metadata=metadata,
            vendor_name=vendor.name,
        )
    for buyer_uid, _buyer_phone in _get_vendor_follower_targets(vendor.id):
        if buyer_uid == vendor.user_id:
            continue
        _notify_user(
            buyer_uid,
            role="customer",
            category=category,
            title=title,
            body=customer_body,
            vendor_id=vendor.id,
            metadata=metadata,
            vendor_name=vendor.name,
        )


def _ensure_order_tracking_code(order: Order) -> str:
    if not order.tracking_code:
        order.tracking_code = f"VV{secrets.token_hex(4).upper()}"
        db.session.flush()
    return order.tracking_code


def _vendor_order_number(order: Order) -> int:
    """Compute the sequential 1-based order number scoped to this order's vendor."""
    return (
        Order.query.filter(
            Order.vendor_id == order.vendor_id,
            Order.id <= order.id,
        ).count()
        or 1
    )


def _order_tracking_url(order: Order) -> str | None:
    code = _ensure_order_tracking_code(order)
    host_url = None
    if request:
        origin = (request.headers.get("Origin") or "").strip().rstrip("/")
        if (origin.startswith("https://") or origin.startswith("http://")) and "localhost" not in origin and "127.0.0.1" not in origin:
            host_url = origin
        else:
            host_url = request.host_url
    return build_public_url(f"/track/{code}", host_url=host_url)


def _record_order_event(
    order_id: int,
    stage: str,
    title: str,
    description: str = "",
    actor_role: str = "system",
) -> OrderEvent:
    ev = OrderEvent(
        order_id=order_id,
        stage=stage,
        title=title[:160],
        description=description,
        actor_role=actor_role,
    )
    db.session.add(ev)
    return ev


def _apply_order_fulfillment(order: Order, payment_mode: str | None = None) -> None:
    """Sync DailyStock sold quantities and optional Transaction when an order completes."""
    vendor = db.session.get(Vendor, order.vendor_id)
    sync_date = vendor_local_date(vendor)
    for item in order.items:
        entry = DailyStock.query.filter_by(
            vendor_id=order.vendor_id,
            product_id=item.product_id,
            stock_date=sync_date,
        ).first()
        if not entry:
            entry = DailyStock(
                vendor_id=order.vendor_id,
                product_id=item.product_id,
                stock_date=sync_date,
                purchased_qty=0,
                unit_cost=0,
                sold_qty=0,
                unit_price=item.unit_price,
            )
            db.session.add(entry)
        entry.sold_qty = round(float(entry.sold_qty or 0) + float(item.quantity), 2)
        if not entry.unit_price:
            entry.unit_price = item.unit_price
    if payment_mode in {"upi", "cash"} and order.total_amount > 0:
        db.session.add(
            Transaction(
                vendor_id=order.vendor_id,
                buyer_id=order.buyer_id,
                amount=order.total_amount,
                mode=payment_mode,
            )
        )


def _restore_cancelled_order_stock(order: Order) -> None:
    """Restore reservation stock when an order is cancelled before fulfillment."""
    for item in order.items:
        vendor_product = (
            VendorProduct.query.filter_by(
                vendor_id=order.vendor_id,
                product_id=item.product_id,
            )
            .with_for_update()
            .first()
        )
        if vendor_product is not None:
            current_stock = float(vendor_product.stock or 0)
            vendor_product.stock = round(current_stock + float(item.quantity), 2)


def _serialize_order_with_tracking(order: Order, viewer_role: str = "customer") -> dict:
    payload = order.to_dict()
    vendor = db.session.get(Vendor, order.vendor_id)
    vendor_name = vendor.name if vendor else None
    v_order_num = _vendor_order_number(order)
    track_url = _order_tracking_url(order)
    items_summary = format_order_items_summary(order.items)
    stage_label = (order.delivery_stage or order.status or "placed").replace("_", " ").title()
    wa_text = format_branded_alert_text(
        brand_name=get_brand_name(vendor_name),
        title=f"Order #{v_order_num} · {stage_label}",
        body=f"{items_summary} · Total ₹{float(order.total_amount or 0):.2f}"
        + (f" ({order.tracking_note})" if order.tracking_note else ""),
        tracking_url=track_url,
    )
    target_phone = (
        order.buyer.phone if viewer_role == "vendor" and order.buyer else (vendor.phone if vendor else None)
    )
    payload["vendor_order_number"] = v_order_num
    payload["vendor_name"] = vendor_name
    payload["full_tracking_url"] = track_url
    payload["whatsapp_share_url"] = build_whatsapp_share_url(target_phone, wa_text)
    return payload


def decode_jwt(token: str) -> dict | None:
    try:
        return jwt.decode(token, app.config["JWT_SECRET_KEY"], algorithms=["HS256"])
    except jwt.InvalidTokenError:
        return None


def require_auth(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        token = get_bearer_token()
        if not token:
            return jsonify({"error": "authorization_required"}), 401

        payload = decode_jwt(token)
        if not payload or "sub" not in payload:
            return jsonify({"error": "invalid_token"}), 401

        try:
            user_id = int(payload["sub"])
        except (TypeError, ValueError):
            return jsonify({"error": "invalid_token"}), 401

        if mongo_store.is_enabled():
            user_doc = mongo_store.get_user_by_id(user_id)
            if not user_doc:
                return jsonify({"error": "user_not_found"}), 401
            profile_doc = (
                mongo_store.get_vendor_by_user_id(user_id)
                if user_doc["role"] == "vendor"
                else mongo_store.get_buyer_by_user_id(user_id)
            )
            user = _sync_sql_user_mirror(user_doc, profile_doc)
        else:
            user = db.session.get(User, user_id)
            if not user:
                return jsonify({"error": "user_not_found"}), 401

        g.current_user = user
        return func(*args, **kwargs)

    return wrapper


def require_role(role):
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            if not hasattr(g, "current_user"):
                return jsonify({"error": "authorization_required"}), 401
            if g.current_user.role != role:
                return jsonify({"error": "forbidden", "message": f"{role} role required"}), 403
            return func(*args, **kwargs)

        return wrapper

    return decorator


@app.errorhandler(413)
def handle_payload_too_large(_err):
    return jsonify({
        "error": "file_too_large",
        "message": "Uploaded payload exceeds the maximum allowed size.",
    }), 413


def make_token(user: User) -> str:
    payload = {
        "sub": str(user.id),
        "role": user.role,
        "exp": datetime.now(timezone.utc) + timedelta(hours=24),
    }
    return jwt.encode(payload, app.config["JWT_SECRET_KEY"], algorithm="HS256")


def _rate_limited_response(retry_after: int, message: str | None = None):
    resp = jsonify({
        "error": "too_many_attempts",
        "message": message or f"Too many attempts. Try again in {retry_after}s.",
        "retry_after_seconds": retry_after,
    })
    resp.status_code = 429
    resp.headers["Retry-After"] = str(max(1, retry_after))
    return resp


@app.post("/api/auth/register")
def register_user():
    """Register a new vendor or customer account.
    ---
    tags:
      - Auth
    responses:
      201:
        description: Account created with JWT token
      400:
        description: Validation error
    """
    client_ip = get_client_ip(request)
    ip_ok, ip_retry = check_rate_limit("register_ip", client_ip, limit=10, window_seconds=60)
    if not ip_ok:
        return _rate_limited_response(ip_retry)

    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400

    required = ["name", "phone", "password", "role"]
    if not all(field in data for field in required):
        return jsonify({"error": "name, phone, password and role are required"}), 400

    name = str(data.get("name") or "").strip()
    phone = str(data.get("phone") or "").strip()
    password = str(data.get("password") or "")
    role = data.get("role")
    if not name or not phone or not password:
        return jsonify({"error": "name, phone, password and role are required"}), 400
    phone_ok, phone_retry = check_rate_limit("register_phone", phone, limit=5, window_seconds=60)
    if not phone_ok:
        return _rate_limited_response(phone_retry)
    pwd_error = validate_password_strength(password)
    if pwd_error:
        return jsonify({"error": "password_too_short", "message": pwd_error}), 400

    if role not in {"vendor", "customer"}:
        return jsonify({"error": "role must be vendor or customer"}), 400

    if mongo_store.is_enabled():
        if mongo_store.get_user_by_phone(phone, role=role):
            return jsonify({
                "error": "phone already registered",
                "message": f"This phone number already has a {role} account. Please sign in instead.",
            }), 400
    elif User.query.filter_by(phone=phone, role=role).first():
        return jsonify({
            "error": "phone already registered",
            "message": f"This phone number already has a {role} account. Please sign in instead.",
        }), 400

    preferred_vendor_id = data.get("preferred_vendor_id")
    if preferred_vendor_id is not None and preferred_vendor_id != "":
        try:
            preferred_vendor_id = parse_int(preferred_vendor_id, "preferred_vendor_id")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        vendor_exists = (
            mongo_store.get_vendor(preferred_vendor_id)
            if mongo_store.is_enabled()
            else db.session.get(Vendor, preferred_vendor_id)
        )
        if not vendor_exists:
            return jsonify({"error": "vendor_not_found"}), 400
    else:
        preferred_vendor_id = None

    password_hash = generate_password_hash(password)
    # Support separate owner/store names: owner_name used for User.name,
    # store_name used for Vendor.name when role==vendor. Fall back to name.
    owner_name = str(data.get("owner_name") or name).strip() or name
    store_name = str(data.get("store_name") or name).strip() or name

    if mongo_store.is_enabled():
        try:
            user_doc, profile_doc = mongo_store.create_user_and_profile(
                owner_name=owner_name,
                store_name=store_name,
                phone=phone,
                password_hash=password_hash,
                role=role,
                preferred_vendor_id=preferred_vendor_id,
                location_lat=data.get("location_lat"),
                location_lng=data.get("location_lng"),
                cart_qr_code=data.get("cart_qr_code"),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        try:
            user = _sync_sql_user_mirror(user_doc, profile_doc)
        except IntegrityError as exc:
            db.session.rollback()
            mongo_store.delete_user_and_profile(user_doc["id"], role)
            app.logger.warning("Register mirror IntegrityError for %s (%s): %s", phone, role, exc)
            return jsonify({
                "error": "phone already registered",
                "message": f"This phone number already has a {role} account. Please sign in instead.",
            }), 400
        except Exception:
            db.session.rollback()
            mongo_store.delete_user_and_profile(user_doc["id"], role)
            raise

        token = make_token(user)
        profile_out = (
            mongo_store.vendor_doc_to_dict(profile_doc)
            if role == "vendor"
            else mongo_store.buyer_doc_to_dict(profile_doc)
        )
        return jsonify({
            "token": token,
            "user": mongo_store.user_doc_to_dict(user_doc),
            "profile": profile_out,
        }), 201

    user = User(name=owner_name, phone=phone,
                password_hash=password_hash, role=role)
    db.session.add(user)
    db.session.flush()

    profile = None
    if role == "vendor":
        profile = Vendor(
            user_id=user.id,
            name=store_name,
            phone=phone,
            location_lat=data.get("location_lat"),
            location_lng=data.get("location_lng"),
            cart_qr_code=data.get("cart_qr_code"),
        )
        db.session.add(profile)
    else:
        profile = Buyer(
            user_id=user.id,
            name=name,
            phone=phone,
            preferred_vendor_id=preferred_vendor_id,
        )
        db.session.add(profile)

    try:
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        app.logger.warning("Register IntegrityError for %s (%s): %s", phone, role, exc)
        return jsonify({
            "error": "phone already registered",
            "message": f"This phone number already has a {role} account. Please sign in instead.",
        }), 400

    token = make_token(user)
    return jsonify({"token": token, "user": user.to_dict(), "profile": profile.to_dict()}), 201


@app.post("/api/auth/login")
def login_user():
    """Sign in with phone and password.
    ---
    tags:
      - Auth
    responses:
      200:
        description: Authenticated user with JWT token
      401:
        description: Invalid credentials
    """
    client_ip = get_client_ip(request)
    ip_ok, ip_retry = check_rate_limit("login_ip", client_ip, limit=25, window_seconds=60)
    if not ip_ok:
        return _rate_limited_response(ip_retry)

    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400

    phone = str(data.get("phone") or "").strip()
    password = data.get("password")
    role = str(data.get("role") or "").strip().lower() or None
    if role is not None and role not in {"vendor", "customer"}:
        return jsonify({"error": "invalid_mode", "message": "role must be vendor or customer"}), 400
    if not phone or not password:
        return jsonify({"error": "phone and password are required"}), 400

    locked, lock_retry = is_login_locked(client_ip, phone)
    if locked:
        return _rate_limited_response(
            lock_retry,
            f"Too many failed sign-in attempts. Wait {lock_retry}s and try again.",
        )

    if mongo_store.is_enabled():
        if role:
            u_doc = mongo_store.get_user_by_phone(phone, role=role)
            candidates = [u_doc] if u_doc else []
        else:
            candidates = mongo_store.get_users_by_phone(phone)
        matched_docs = [doc for doc in candidates if check_password_hash(doc["password_hash"], password)]
        if not matched_docs:
            now_locked, retry_sec = record_login_failure(client_ip, phone)
            if now_locked:
                return _rate_limited_response(
                    retry_sec,
                    f"Too many failed sign-in attempts. Wait {retry_sec}s and try again.",
                )
            return jsonify({"error": "invalid_credentials"}), 401
        if len(matched_docs) > 1:
            clear_login_failures(client_ip, phone)
            return jsonify({
                "error": "choose_role",
                "roles": [doc["role"] for doc in matched_docs],
                "message": "This phone has both Vendor and Customer accounts. Choose which account to sign in to.",
            }), 409
        clear_login_failures(client_ip, phone)
        user_doc = matched_docs[0]
        profile_doc = (
            mongo_store.get_vendor_by_user_id(user_doc["id"])
            if user_doc["role"] == "vendor"
            else mongo_store.get_buyer_by_user_id(user_doc["id"])
        )
        user = _sync_sql_user_mirror(user_doc, profile_doc)
        token = make_token(user)
        profile_out = None
        if profile_doc:
            profile_out = (
                mongo_store.vendor_doc_to_dict(profile_doc)
                if user_doc["role"] == "vendor"
                else mongo_store.buyer_doc_to_dict(profile_doc)
            )
        return jsonify({
            "token": token,
            "user": mongo_store.user_doc_to_dict(user_doc),
            "profile": profile_out,
        })

    query = User.query.filter_by(phone=phone)
    if role:
        query = query.filter_by(role=role)
    candidates = query.all()
    matched = [u for u in candidates if check_password_hash(u.password_hash, password)]
    if not matched:
        now_locked, retry_sec = record_login_failure(client_ip, phone)
        if now_locked:
            return _rate_limited_response(
                retry_sec,
                f"Too many failed sign-in attempts. Wait {retry_sec}s and try again.",
            )
        return jsonify({"error": "invalid_credentials"}), 401
    if len(matched) > 1:
        clear_login_failures(client_ip, phone)
        return jsonify({
            "error": "choose_role",
            "roles": [u.role for u in matched],
            "message": "This phone has both Vendor and Customer accounts. Choose which account to sign in to.",
        }), 409
    clear_login_failures(client_ip, phone)
    user = matched[0]

    token = make_token(user)
    profile = None
    if user.role == "vendor" and user.vendor_profile:
        profile = user.vendor_profile.to_dict()
    elif user.role == "customer" and user.buyer_profile:
        profile = user.buyer_profile.to_dict()

    return jsonify({"token": token, "user": user.to_dict(), "profile": profile})


@app.get("/api/auth/me")
@require_auth
def auth_me():
    user = g.current_user
    profile = None
    if user.role == "vendor" and user.vendor_profile:
        profile = user.vendor_profile.to_dict()
    elif user.role == "customer" and user.buyer_profile:
        profile = user.buyer_profile.to_dict()
    return jsonify({"user": user.to_dict(), "profile": profile})


def _find_accounts_for_phone(phone: str, role: str | None = None) -> list[User]:
    clean_phone = (phone or "").strip()
    clean_role = (role or "").strip().lower() or None
    if not clean_phone:
        return []
    if mongo_store.is_enabled():
        if clean_role:
            u_doc = mongo_store.get_user_by_phone(clean_phone, role=clean_role)
            docs = [u_doc] if u_doc else []
        else:
            docs = mongo_store.get_users_by_phone(clean_phone)
        out: list[User] = []
        for user_doc in docs:
            profile_doc = (
                mongo_store.get_vendor_by_user_id(user_doc["id"])
                if user_doc["role"] == "vendor"
                else mongo_store.get_buyer_by_user_id(user_doc["id"])
            )
            out.append(_sync_sql_user_mirror(user_doc, profile_doc))
        return out
    q = User.query.filter_by(phone=clean_phone)
    if clean_role:
        q = q.filter_by(role=clean_role)
    return q.all()


def _set_user_password(user: User, new_password: str) -> None:
    new_hash = generate_password_hash(new_password)
    user.password_hash = new_hash
    db.session.commit()
    if mongo_store.is_enabled():
        mongo_store.update_user_password(user.id, new_hash)


@app.post("/api/auth/reset-password/request")
def request_password_reset():
    """Start password reset by generating a 6-digit OTP and dispatching via Push/WhatsApp/SMS."""
    client_ip = get_client_ip(request)
    ip_ok, ip_retry = check_rate_limit("reset_req_ip", client_ip, limit=15, window_seconds=60)
    if not ip_ok:
        return _rate_limited_response(ip_retry)

    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400
    phone = str(data.get("phone") or "").strip()
    role = str(data.get("role") or "").strip().lower() or None
    if not phone:
        return jsonify({"error": "phone is required"}), 400

    phone_ok, phone_retry = check_rate_limit("reset_req_phone", phone, limit=5, window_seconds=60)
    if not phone_ok:
        return _rate_limited_response(phone_retry)

    generic_msg = (
        "If an account exists for that phone number with an enabled OTP channel, "
        "a 6-digit verification code has been sent."
    )
    accounts = _find_accounts_for_phone(phone, role=role)
    if not accounts:
        return jsonify({
            "sent": True,
            "otp_delivered": False,
            "channels": [],
            "expires_in_minutes": 10,
            "message": generic_msg,
        })
    if len(accounts) > 1:
        return jsonify({
            "error": "choose_role",
            "roles": [u.role for u in accounts],
            "message": "This phone has both Vendor and Customer accounts. Choose which account password to reset.",
        }), 409
    user = accounts[0]

    PasswordResetCode.query.filter_by(user_id=user.id, used=False).update({"used": True}, synchronize_session=False)
    otp = f"{secrets.randbelow(900000) + 100000}"
    reset_row = PasswordResetCode(
        user_id=user.id,
        phone=user.phone,
        code_hash=generate_password_hash(otp),
        otp_delivered=False,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
    )
    db.session.add(reset_row)
    db.session.commit()

    notify_res = _notify_user(
        user.id,
        role=user.role,
        category="security",
        title="Password reset OTP",
        body=f"Your Veggie Vendor password reset code is {otp}. Valid for 10 minutes.",
        metadata={"expires_in_minutes": 10},
        phone=user.phone,
    )
    channels = (notify_res or {}).get("channels") or ["in_app"]
    delivered_channels = [ch for ch in channels if ch in {"fcm_push", "whatsapp_cloud", "twilio_sms"}]
    delivered_off_app = bool(delivered_channels)
    if delivered_off_app:
        reset_row.otp_delivered = True
        db.session.commit()

    return jsonify({
        "sent": True,
        "otp_delivered": delivered_off_app,
        "channels": delivered_channels,
        "expires_in_minutes": 10,
        "message": generic_msg,
    })


@app.post("/api/auth/reset-password/confirm")
def confirm_password_reset():
    """Strictly verify an off-app 6-digit OTP and update the user's password."""
    client_ip = get_client_ip(request)
    ip_ok, ip_retry = check_rate_limit("reset_conf_ip", client_ip, limit=15, window_seconds=60)
    if not ip_ok:
        return _rate_limited_response(ip_retry)

    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400
    phone = str(data.get("phone") or "").strip()
    role = str(data.get("role") or "").strip().lower() or None
    new_password = str(data.get("new_password") or "")
    otp = str(data.get("otp") or "").strip()

    if not phone or not new_password:
        return jsonify({"error": "phone and new_password are required"}), 400
    phone_ok, phone_retry = check_rate_limit("reset_conf_phone", phone, limit=5, window_seconds=60)
    if not phone_ok:
        return _rate_limited_response(phone_retry)

    pwd_error = validate_password_strength(new_password)
    if pwd_error:
        return jsonify({"error": "password_too_short", "message": pwd_error}), 400

    uniform_invalid = jsonify({
        "error": "invalid_verification",
        "message": "Invalid or expired 6-digit OTP verification code.",
    }), 400

    accounts = _find_accounts_for_phone(phone, role=role)
    if not accounts:
        return uniform_invalid
    if len(accounts) > 1:
        return jsonify({
            "error": "choose_role",
            "roles": [u.role for u in accounts],
            "message": "This phone has both Vendor and Customer accounts. Choose which account password to reset.",
        }), 409
    user = accounts[0]

    reset_row = (
        PasswordResetCode.query.filter_by(user_id=user.id, used=False)
        .order_by(PasswordResetCode.id.desc())
        .first()
    )
    if reset_row is None:
        return uniform_invalid

    expires_at = reset_row.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < datetime.now(timezone.utc):
        reset_row.used = True
        db.session.commit()
        return jsonify({"error": "reset_code_expired", "message": "Reset code expired. Please request a new one."}), 400

    if reset_row.attempts >= 5:
        reset_row.used = True
        db.session.commit()
        return jsonify({"error": "too_many_attempts", "message": "Too many failed attempts. Request a new reset code."}), 400

    if not reset_row.otp_delivered:
        return jsonify({
            "error": "otp_channel_unavailable",
            "message": "Password reset requires a verified OTP delivered via SMS, WhatsApp, or Push notification.",
        }), 400

    otp_valid = bool(otp and check_password_hash(reset_row.code_hash, otp))
    if not otp_valid:
        reset_row.attempts += 1
        db.session.commit()
        return uniform_invalid

    reset_row.used = True
    _set_user_password(user, new_password)
    _notify_user(
        user.id,
        role=user.role,
        category="security",
        title="Password updated",
        body="Your Veggie Vendor password was reset successfully.",
        phone=user.phone,
    )
    return jsonify({"reset": True, "message": "Password reset successfully. You can sign in now."})


@app.post("/api/auth/change-password")
@require_auth
def change_password():
    """Change password for the currently signed-in user."""
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400
    current_password = str(data.get("current_password") or "")
    new_password = str(data.get("new_password") or "")
    if not current_password or not new_password:
        return jsonify({"error": "current_password and new_password are required"}), 400
    pwd_error = validate_password_strength(new_password)
    if pwd_error:
        return jsonify({"error": "password_too_short", "message": pwd_error}), 400

    user = g.current_user
    if not check_password_hash(user.password_hash, current_password):
        return jsonify({"error": "invalid_credentials", "message": "Current password is incorrect."}), 400

    _set_user_password(user, new_password)
    return jsonify({"updated": True})


# ---------- Products ----------

@app.get("/api/products")
def list_products():
    """List all products in the catalog.
    ---
    tags:
      - Products
    responses:
      200:
        description: List of products
        schema:
          type: array
          items:
            type: object
            properties:
              id: {type: integer}
              name: {type: string}
              name_ta: {type: string}
              name_hi: {type: string}
              unit: {type: string}
    """
    products = Product.query.order_by(Product.name.asc(), Product.id.asc()).all()
    return jsonify([p.to_dict() for p in products])


def _get_or_create_product(
    raw_name: str,
    *,
    unit: str | None = None,
    category: str | None = None,
    name_ta: str | None = None,
    name_hi: str | None = None,
    common_spellings: str | None = None,
) -> tuple[Product, bool]:
    """Resolve a raw name (English, Tanglish like 'thakkali', Hinglish, Tamil, or Hindi)
    and return (Product, created_now)."""
    resolved = translate_product_metadata(
        raw_name,
        name_ta=name_ta,
        name_hi=name_hi,
        common_spellings=common_spellings,
        unit=unit,
    )
    canonical = resolved["name"]

    # Check both canonical name and raw typed name (case-insensitive)
    existing = Product.query.filter(db.func.lower(Product.name) == canonical.lower()).first()
    if existing is None and raw_name.strip().lower() != canonical.lower():
        existing = Product.query.filter(db.func.lower(Product.name) == raw_name.strip().lower()).first()
    if existing is None:
        # Also match against common_spellings of existing DB products
        raw_low = raw_name.strip().lower()
        for prod in Product.query.all():
            aliases = {a.strip().lower() for a in (prod.common_spellings or "").split(",") if a.strip()}
            if raw_low in aliases or canonical.lower() in aliases:
                existing = prod
                break

    if existing is not None:
        if not existing.name_ta and resolved["name_ta"]:
            existing.name_ta = resolved["name_ta"]
        if not existing.name_hi and resolved["name_hi"]:
            existing.name_hi = resolved["name_hi"]
        merged_aliases = [
            a.strip() for a in (existing.common_spellings or "").split(",") if a.strip()
        ]
        seen = {a.lower() for a in merged_aliases}
        for candidate in resolved["common_spellings"].split(","):
            cand = candidate.strip()
            if cand and cand.lower() not in seen:
                merged_aliases.append(cand)
                seen.add(cand.lower())
        existing.common_spellings = ",".join(merged_aliases)[:200] or None
        return existing, False

    product = Product(
        name=canonical,
        name_ta=resolved["name_ta"] or None,
        name_hi=resolved["name_hi"] or None,
        common_spellings=resolved["common_spellings"] or None,
        unit=(unit or resolved.get("unit") or "kg").strip().lower()[:10] or "kg",
        category=(category or resolved.get("category") or "vegetable").strip()[:40] or "vegetable",
    )
    db.session.add(product)
    db.session.flush()
    return product, True


@app.post("/api/products")
@require_auth
@require_role("vendor")
def create_product():
    """Create or resolve a product in the shared catalog (handles Tanglish/Hinglish & auto-translates)."""
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400
    raw_name = str(data.get("name") or "").strip()
    if not raw_name:
        return jsonify({"error": "name is required"}), 400

    product, created = _get_or_create_product(
        raw_name,
        unit=data.get("unit"),
        category=data.get("category"),
        name_ta=data.get("name_ta"),
        name_hi=data.get("name_hi"),
        common_spellings=data.get("common_spellings"),
    )
    db.session.commit()
    return jsonify(product.to_dict()), (201 if created else 200)


@app.get("/api/market-prices")
def get_market_price():
    """Fetch suggested Indian retail INR price per unit for a produce/essential item."""
    name = (request.args.get("name") or request.args.get("q") or "").strip()
    unit = (request.args.get("unit") or "").strip() or None
    if not name:
        return jsonify({"error": "name query parameter is required"}), 400
    try:
        info = fetch_market_price(
            name,
            unit=unit,
            allow_live_web=not bool(app.config.get("TESTING")),
        )
        return jsonify(info)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


def _auto_fill_listing_image_if_missing(vp: VendorProduct, product: Product | None) -> None:
    """When no custom image was uploaded on a non-test listing, auto-resolve an internet/AI photo."""
    if vp.image_url or product is None or app.config.get("TESTING"):
        return
    try:
        info = fetch_produce_image_url(
            product.name,
            product.category,
            allow_live_web=True,
            use_ai=True,
        )
        resolved_url = info.get("image_url")
        if isinstance(resolved_url, str) and resolved_url.startswith("https://"):
            vp.image_url = resolved_url[:500]
    except Exception:
        pass


@app.get("/api/produce-images/lookup")
def lookup_produce_image():
    """Analyze a produce item name via AI + Wikipedia/Wikimedia and return an image URL + SVG fallback."""
    name = (request.args.get("name") or request.args.get("q") or "").strip()
    category = (request.args.get("category") or "vegetable").strip().lower() or "vegetable"
    if not name:
        return jsonify({"error": "name query parameter is required"}), 400
    allow_live = not bool(app.config.get("TESTING"))
    info = fetch_produce_image_url(name, category, allow_live_web=allow_live, use_ai=True)
    return jsonify(info)


@app.get("/api/produce-image")
def serve_produce_default_image():
    """Serve a real produce photo redirect via Wikimedia/AI or crisp custom SVG fallback."""
    name = (request.args.get("name") or "Fresh Produce").strip() or "Fresh Produce"
    category = (request.args.get("category") or "vegetable").strip().lower() or "vegetable"
    fmt = (request.args.get("format") or "auto").strip().lower()

    if fmt != "svg" and not app.config.get("TESTING"):
        try:
            info = fetch_produce_image_url(name, category, allow_live_web=True, use_ai=True)
            img_url = info.get("image_url")
            if isinstance(img_url, str) and img_url.startswith("https://"):
                resp = redirect(img_url, code=302)
                resp.headers["Cache-Control"] = "public, max-age=86400"
                return resp
        except Exception:
            pass

    svg = build_produce_svg(name, category)
    return Response(
        svg,
        mimetype="image/svg+xml",
        headers={"Cache-Control": "public, max-age=3600"},
    )


# ---------- Vendors ----------

@app.get("/api/vendors/<int:vendor_id>")
def get_vendor(vendor_id):
    """Get a vendor's profile.
    ---
    tags:
      - Vendors
    parameters:
      - name: vendor_id
        in: path
        type: integer
        required: true
    responses:
      200:
        description: Vendor profile
      404:
        description: Vendor not found
    """
    if mongo_store.is_enabled():
        v_doc = mongo_store.get_vendor(vendor_id)
        if v_doc is None:
            return jsonify({"error": "vendor_not_found"}), 404
        return jsonify(mongo_store.vendor_doc_to_dict(v_doc))
    vendor = db.session.get(Vendor, vendor_id)
    if vendor is None:
        return jsonify({"error": "vendor_not_found"}), 404
    return jsonify(vendor.to_dict())


@app.patch("/api/vendors/<int:vendor_id>")
@require_auth
@require_role("vendor")
def update_vendor(vendor_id):
    """Update a vendor's store settings and availability.
    ---
    tags:
      - Vendors
    parameters:
      - name: vendor_id
        in: path
        type: integer
        required: true
    responses:
      200:
        description: Updated vendor profile
      403:
        description: Forbidden
      404:
        description: Vendor not found
    """
    vendor = db.session.get(Vendor, vendor_id)
    if vendor is None:
        return jsonify({"error": "vendor_not_found"}), 404
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403

    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400

    if "name" in data:
        name = str(data.get("name") or "").strip()
        if not name:
            return jsonify({"error": "name cannot be empty"}), 400
        vendor.name = name
    if "available" in data:
        vendor.available = bool(data["available"])
    if "is_mobile" in data:
        vendor.is_mobile = bool(data["is_mobile"])
    if "opening_hours" in data:
        try:
            vendor.opening_hours = validate_opening_hours(data["opening_hours"])
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
    if "category" in data:
        category = str(data.get("category") or "").strip()
        if not category:
            return jsonify({"error": "category cannot be empty"}), 400
        vendor.category = category[:40]
    if "upi_id" in data:
        upi_id = str(data.get("upi_id") or "").strip()
        if upi_id and "@" not in upi_id:
            return jsonify({"error": "upi_id must be a valid UPI ID like name@bank"}), 400
        vendor.upi_id = upi_id or None
    if "payment_qr_url" in data:
        qr_val = str(data.get("payment_qr_url") or "").strip()
        if qr_val and not (qr_val.startswith("http://") or qr_val.startswith("https://") or qr_val.startswith("/api/uploads/")):
            return jsonify({"error": "invalid_image_url", "message": "Provide an HTTP or HTTPS image URL"}), 400
        vendor.payment_qr_url = qr_val[:500] or None
    if "location_lat" in data and data["location_lat"] is not None:
        try:
            lat = float(data["location_lat"])
        except (TypeError, ValueError):
            return jsonify({"error": "location_lat must be a number"}), 400
        if not (-90 <= lat <= 90):
            return jsonify({"error": "location_lat must be between -90 and 90"}), 400
        vendor.location_lat = lat
    if "location_lng" in data and data["location_lng"] is not None:
        try:
            lng = float(data["location_lng"])
        except (TypeError, ValueError):
            return jsonify({"error": "location_lng must be a number"}), 400
        if not (-180 <= lng <= 180):
            return jsonify({"error": "location_lng must be between -180 and 180"}), 400
        vendor.location_lng = lng

    db.session.commit()
    store_fields_changed = [
        k for k in ("name", "available", "is_mobile", "opening_hours", "upi_id", "location_lat", "location_lng", "payment_qr_url")
        if k in data
    ]
    if store_fields_changed:
        status_txt = "Open" if vendor.available else "Closed"
        _notify_vendor_and_followers(
            vendor,
            category="store_update",
            title=f"{vendor.name} · Store updated ({status_txt})",
            vendor_body=f"Your store settings updated ({status_txt}, hours {vendor.opening_hours}).",
            customer_body=f"{vendor.name} is now {status_txt} (hours {vendor.opening_hours}).",
            metadata={"available": bool(vendor.available), "fields": store_fields_changed},
        )
    if mongo_store.is_enabled():
        mongo_updates = {
            "name": vendor.name,
            "available": bool(vendor.available),
            "is_mobile": bool(vendor.is_mobile),
            "opening_hours": vendor.opening_hours,
            "category": vendor.category,
            "upi_id": vendor.upi_id,
            "payment_qr_url": vendor.payment_qr_url,
            "location_lat": vendor.location_lat,
            "location_lng": vendor.location_lng,
        }
        updated_doc = mongo_store.update_vendor(vendor_id, mongo_updates)
        if updated_doc is not None:
            return jsonify(mongo_store.vendor_doc_to_dict(updated_doc))
    return jsonify(vendor.to_dict())


def _all_vendor_dicts() -> list[dict]:
    """Return every vendor across MongoDB and SQL without duplicates, sorted by id."""
    sql_vendors = [v.to_dict() for v in Vendor.query.order_by(Vendor.id.asc()).all()]
    if not mongo_store.is_enabled():
        return sql_vendors

    by_id: dict[int, dict] = {}
    seen_phones: set[str] = set()
    for raw in mongo_store.list_vendors():
        d = mongo_store.vendor_doc_to_dict(raw)
        vid = int(d["id"])
        by_id[vid] = d
        phone = str(d.get("phone") or "").strip()
        if phone:
            seen_phones.add(phone)

    for d in sql_vendors:
        vid = int(d["id"])
        phone = str(d.get("phone") or "").strip()
        if vid not in by_id and (not phone or phone not in seen_phones):
            by_id[vid] = d
            if phone:
                seen_phones.add(phone)

    return [by_id[k] for k in sorted(by_id)]


@app.get("/api/vendors")
def list_vendors():
    """List all vendors.
    ---
    tags:
      - Vendors
    responses:
      200:
        description: List of vendors
    """
    vendor_dicts = _all_vendor_dicts()
    return jsonify([
        {
            "id": v["id"],
            "name": v["name"],
            "location_lat": v["location_lat"],
            "location_lng": v["location_lng"],
            "opening_hours": v["opening_hours"],
            "rating": v["rating"],
            "available": bool(v["available"]),
            "is_mobile": bool(v["is_mobile"]),
            "upi_id": v["upi_id"],
            "payment_qr_url": v.get("payment_qr_url"),
        }
        for v in vendor_dicts
    ])


@app.get("/api/vendors/nearby")
def nearby_vendors():
    """Find vendors near a latitude/longitude.
    ---
    tags:
      - Vendors
    parameters:
      - name: lat
        in: query
        type: number
        required: true
      - name: lng
        in: query
        type: number
        required: true
      - name: radius_km
        in: query
        type: number
        required: false
    responses:
      200:
        description: Nearby vendors sorted by distance
      400:
        description: Missing or invalid coordinates
    """
    try:
        lat = float(request.args.get("lat", ""))
        lng = float(request.args.get("lng", ""))
    except (ValueError, TypeError):
        return jsonify({"error": "lat and lng query parameters are required (numbers)"}), 400

    try:
        radius_km = parse_positive_number(request.args.get("radius_km", 5), "radius_km")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    # Haversine formula in Python; small dataset so pull into memory
    from math import radians, sin, cos, asin, sqrt

    def haversine_km(lat1, lon1, lat2, lon2):
        # convert decimal degrees to radians
        lat1, lon1, lat2, lon2 = map(radians, [lat1, lon1, lat2, lon2])
        dlat = lat2 - lat1
        dlon = lon2 - lon1
        a = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
        c = 2 * asin(sqrt(a))
        return 6371 * c

    vendors = []
    source_vendors = [
        d for d in _all_vendor_dicts()
        if d.get("location_lat") is not None and d.get("location_lng") is not None
    ]
    for d in source_vendors:
        dist = haversine_km(lat, lng, d["location_lat"], d["location_lng"])
        if dist <= radius_km:
            d["distance_km"] = round(dist, 3)
            # compute open_now from opening_hours simple string
            try:
                opening_hours = d.get("opening_hours") or ""
                if opening_hours and '-' in opening_hours:
                    start_s, end_s = opening_hours.split('-', 1)
                else:
                    start_s, end_s = "09:00", "21:00"
                try:
                    local_zone = ZoneInfo(d.get("timezone") or "Asia/Kolkata")
                except ZoneInfoNotFoundError:
                    local_zone = ZoneInfo("Asia/Kolkata")
                now_t = datetime.now(local_zone).time().replace(tzinfo=None)
                from datetime import time as dtime

                def parse_hm(s):
                    h, m = map(int, s.split(':'))
                    return dtime(h, m)
                open_now = parse_hm(start_s) <= now_t <= parse_hm(end_s)
            except Exception:
                open_now = True
            d["open_now"] = open_now and bool(d.get("available"))
            vendors.append(d)

    # sort by distance
    vendors.sort(key=lambda x: x.get("distance_km", 9999))
    return jsonify(vendors)


@app.get("/api/buyers")
@require_auth
@require_role("vendor")
def list_buyers():
    """List all buyers."""
    if mongo_store.is_enabled():
        return jsonify([mongo_store.buyer_doc_to_dict(b) for b in mongo_store.list_buyers()])
    buyers = Buyer.query.all()
    return jsonify([buyer.to_dict() for buyer in buyers])


# ---------- Daily stock (vendor purchase/sale entry) ----------

@app.post("/api/stock")
@require_auth
@require_role("vendor")
def add_stock_entry():
    """Log a purchase and/or sale for a product on a given day.
    Called repeatedly through the day as sales happen; upserts the row
    for that vendor+product+date.
    ---
    tags:
      - Stock
    parameters:
      - name: body
        in: body
        required: true
        schema:
          type: object
          required: [vendor_id, product_id]
          properties:
            vendor_id: {type: integer}
            product_id: {type: integer}
            stock_date: {type: string, example: "2026-07-04"}
            purchased_qty: {type: number}
            unit_cost: {type: number}
            sold_qty: {type: number}
            unit_price: {type: number}
    responses:
      201:
        description: Stock entry created or updated
      400:
        description: Missing required fields
    """
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400

    required = ["vendor_id", "product_id"]
    if not all(k in data for k in required):
        return jsonify({"error": "vendor_id and product_id are required"}), 400

    try:
        stock_date = parse_date(data.get("stock_date"))
        vendor_id = parse_int(data["vendor_id"], "vendor_id")
        product_id = parse_int(data["product_id"], "product_id")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403
    if not db.session.get(Product, product_id):
        return jsonify({"error": "product_not_found", "message": "Product does not exist"}), 400

    numeric_fields = ("purchased_qty", "unit_cost", "sold_qty", "unit_price")
    try:
        for field in numeric_fields:
            if field in data:
                data[field] = parse_non_negative_number(data[field], field)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    entry = DailyStock.query.filter_by(
        vendor_id=vendor_id,
        product_id=product_id,
        stock_date=stock_date,
    ).first()
    if not entry:
        entry = DailyStock(
            vendor_id=vendor_id,
            product_id=product_id,
            stock_date=stock_date,
        )
        db.session.add(entry)

    if "purchased_qty" in data:
        entry.purchased_qty = data["purchased_qty"]
    if "unit_cost" in data:
        entry.unit_cost = data["unit_cost"]
    if "sold_qty" in data:
        entry.sold_qty = data["sold_qty"]
    if "unit_price" in data:
        entry.unit_price = data["unit_price"]

    db.session.commit()
    prod_obj = db.session.get(Product, product_id)
    vendor_obj = db.session.get(Vendor, vendor_id)
    prod_label = prod_obj.name if prod_obj else f"Product #{product_id}"
    qty_note = f"{entry.purchased_qty} {prod_obj.unit}" if prod_obj and entry.purchased_qty else "updated"
    rate_note = f" @ ₹{entry.unit_price:.2f}/{prod_obj.unit}" if prod_obj and entry.unit_price else ""
    _notify_vendor_and_followers(
        vendor_obj,
        category="catalog_update",
        title=f"Daily stock updated · {prod_label}",
        vendor_body=f"Logged {prod_label} ({qty_note}{rate_note}) for {stock_date.isoformat()}.",
        customer_body=f"{vendor_obj.name if vendor_obj else 'Store'} updated fresh stock: {prod_label} ({qty_note}{rate_note}).",
        metadata={"product_id": product_id, "stock_date": stock_date.isoformat()},
    )
    return jsonify(entry.to_dict()), 201


@app.get("/api/vendors/<int:vendor_id>/qr.svg")
def get_vendor_qr_svg(vendor_id):
    """Return a scannable SVG QR code linking directly to this vendor's customer storefront."""
    vendor = db.session.get(Vendor, vendor_id)
    if vendor is None:
        return jsonify({"error": "vendor_not_found"}), 404
    base_url = (request.args.get("base_url") or request.host_url).rstrip("/")
    target_url = f"{base_url}/customer/main?vendor={vendor_id}"
    try:
        svg = render_qr_svg(target_url)
    except ValueError:
        svg = render_qr_svg(f"/customer/main?vendor={vendor_id}")
    return Response(svg, mimetype="image/svg+xml")


@app.post("/api/vendors/<int:vendor_id>/stock/copy-previous")
@require_auth
@require_role("vendor")
def copy_previous_stock(vendor_id):
    """Copy the most recent previous day's products and prices into target_date (default today)."""
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400
    try:
        target_date = parse_date(data.get("target_date")) if data.get("target_date") else vendor_local_date(g.current_user.vendor_profile)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    latest_prev = (
        DailyStock.query.filter(
            DailyStock.vendor_id == vendor_id,
            DailyStock.stock_date < target_date,
        )
        .order_by(DailyStock.stock_date.desc())
        .first()
    )
    if not latest_prev:
        return jsonify({"copied": 0, "source_date": None, "target_date": target_date.isoformat(), "items": []})

    source_date = latest_prev.stock_date
    prev_entries = DailyStock.query.filter_by(vendor_id=vendor_id, stock_date=source_date).all()
    existing_product_ids = {
        row.product_id
        for row in DailyStock.query.filter_by(vendor_id=vendor_id, stock_date=target_date).all()
    }
    created = []
    for prev in prev_entries:
        if prev.product_id in existing_product_ids:
            continue
        entry = DailyStock(
            vendor_id=vendor_id,
            product_id=prev.product_id,
            stock_date=target_date,
            purchased_qty=prev.purchased_qty,
            unit_cost=prev.unit_cost,
            sold_qty=0,
            unit_price=prev.unit_price,
        )
        db.session.add(entry)
        created.append(entry)
    db.session.commit()
    if created:
        vendor_obj = db.session.get(Vendor, vendor_id)
        _notify_vendor_and_followers(
            vendor_obj,
            category="catalog_update",
            title=f"Today's stock ready · {len(created)} item(s)",
            vendor_body=f"Copied {len(created)} item(s) into {target_date.isoformat()} stock.",
            customer_body=f"{vendor_obj.name if vendor_obj else 'Store'} refreshed {len(created)} fresh produce item(s) for today.",
            metadata={"copied": len(created), "stock_date": target_date.isoformat()},
        )
    return jsonify({
        "copied": len(created),
        "source_date": source_date.isoformat(),
        "target_date": target_date.isoformat(),
        "items": [e.to_dict() for e in created],
    }), 201


@app.get("/api/vendors/<int:vendor_id>/stock")
@require_auth
@require_role("vendor")
def get_stock(vendor_id):
    """Get a vendor's stock entries for a given date.
    ---
    tags:
      - Stock
    parameters:
      - name: vendor_id
        in: path
        type: integer
        required: true
      - name: date
        in: query
        type: string
        required: false
        description: Defaults to today. Format YYYY-MM-DD.
    responses:
      200:
        description: List of stock entries
    """
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403
    try:
        stock_date = parse_date(request.args.get("date"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    entries = DailyStock.query.filter_by(
        vendor_id=vendor_id, stock_date=stock_date
    ).all()
    return jsonify([e.to_dict() for e in entries])


@app.get("/api/vendors/<int:vendor_id>/summary")
@require_auth
@require_role("vendor")
def profit_loss_summary(vendor_id):
    """Daily profit/loss rollup — the core 'how did today go' screen.
    ---
    tags:
      - Stock
    parameters:
      - name: vendor_id
        in: path
        type: integer
        required: true
      - name: date
        in: query
        type: string
        required: false
        description: Defaults to today. Format YYYY-MM-DD.
    responses:
      200:
        description: Profit/loss summary with line items
    """
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403
    try:
        stock_date = parse_date(request.args.get("date"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    entries = DailyStock.query.filter_by(
        vendor_id=vendor_id, stock_date=stock_date
    ).all()

    total_cost = sum(e.cost_total for e in entries)
    total_revenue = sum(e.revenue_total for e in entries)

    return jsonify(
        {
            "date": stock_date.isoformat(),
            "total_cost": round(total_cost, 2),
            "total_revenue": round(total_revenue, 2),
            "total_profit": round(total_revenue - total_cost, 2),
            "items": [e.to_dict() for e in entries],
        }
    )


@app.get("/api/vendors/<int:vendor_id>/weekly-summary")
@require_auth
@require_role("vendor")
def weekly_profit_summary(vendor_id):
    """7-day revenue/cost/profit trend and best/worst performing produce items."""
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403
    end_date = vendor_local_date(g.current_user.vendor_profile)
    start_date = end_date - timedelta(days=6)
    entries = (
        DailyStock.query.filter(
            DailyStock.vendor_id == vendor_id,
            DailyStock.stock_date >= start_date,
            DailyStock.stock_date <= end_date,
        )
        .order_by(DailyStock.stock_date.asc(), DailyStock.id.asc())
        .all()
    )

    by_day = {
        (start_date + timedelta(days=offset)).isoformat(): {
            "date": (start_date + timedelta(days=offset)).isoformat(),
            "cost": 0.0,
            "revenue": 0.0,
            "profit": 0.0,
        }
        for offset in range(7)
    }
    by_product: dict[int, dict] = {}
    for entry in entries:
        iso = entry.stock_date.isoformat()
        cost = float(entry.cost_total or 0)
        rev = float(entry.revenue_total or 0)
        prof = rev - cost
        if iso in by_day:
            by_day[iso]["cost"] += cost
            by_day[iso]["revenue"] += rev
            by_day[iso]["profit"] += prof

        prod = entry.product
        pid = entry.product_id
        bucket = by_product.setdefault(
            pid,
            {
                "product_id": pid,
                "product_name": prod.name if prod else f"Product #{pid}",
                "product_name_ta": prod.name_ta if prod else None,
                "product_name_hi": prod.name_hi if prod else None,
                "unit": prod.unit if prod else "kg",
                "revenue": 0.0,
                "cost": 0.0,
                "profit": 0.0,
                "sold_qty": 0.0,
            },
        )
        bucket["revenue"] += rev
        bucket["cost"] += cost
        bucket["profit"] += prof
        bucket["sold_qty"] += float(entry.sold_qty or 0)

    days = [
        {
            "date": row["date"],
            "cost": round(row["cost"], 2),
            "revenue": round(row["revenue"], 2),
            "profit": round(row["profit"], 2),
        }
        for row in by_day.values()
    ]
    items = [
        {
            **row,
            "revenue": round(row["revenue"], 2),
            "cost": round(row["cost"], 2),
            "profit": round(row["profit"], 2),
            "sold_qty": round(row["sold_qty"], 2),
        }
        for row in by_product.values()
    ]
    sorted_items = sorted(items, key=lambda r: r["profit"], reverse=True)
    return jsonify({
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "total_revenue": round(sum(d["revenue"] for d in days), 2),
        "total_cost": round(sum(d["cost"] for d in days), 2),
        "total_profit": round(sum(d["profit"] for d in days), 2),
        "days": days,
        "best_items": sorted_items[:3],
        "worst_items": list(reversed(sorted_items[-3:])) if len(sorted_items) > 1 else [],
    })


# ---------- Buyer demand requests ("Tomorrow's list") ----------

@app.post("/api/demand")
@require_auth
@require_role("customer")
def submit_demand_request():
    """Submit one item of a buyer's demand request for a future pickup date.
    The frontend calls this once per item in the buyer's list.
    ---
    tags:
      - Demand
    parameters:
      - name: body
        in: body
        required: true
        schema:
          type: object
          required: [buyer_id, vendor_id, product_id, quantity, requested_for_date]
          properties:
            buyer_id: {type: integer}
            vendor_id: {type: integer}
            product_id: {type: integer}
            quantity: {type: number}
            requested_for_date: {type: string, example: "2026-07-05"}
    responses:
      201:
        description: Demand request created
      400:
        description: Missing required fields
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400
    required = ["vendor_id", "product_id", "quantity", "requested_for_date"]
    if not all(k in data for k in required):
        return jsonify({"error": f"required fields: {required}"}), 400
    if g.current_user.buyer_profile is None:
        return jsonify({"error": "forbidden", "message": "customer profile required"}), 403
    try:
        vendor_id = parse_int(data["vendor_id"], "vendor_id")
        product_id = parse_int(data["product_id"], "product_id")
        quantity = parse_positive_number(data["quantity"], "quantity")
        requested_for_date = parse_date(data["requested_for_date"])
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if not db.session.get(Vendor, vendor_id):
        return jsonify({"error": "vendor_not_found"}), 400
    if not db.session.get(Product, product_id):
        return jsonify({"error": "product_not_found"}), 400

    req_entry = DemandRequest(
        buyer_id=g.current_user.buyer_profile.id,
        vendor_id=vendor_id,
        product_id=product_id,
        quantity=quantity,
        requested_for_date=requested_for_date,
        status="pending",
    )
    db.session.add(req_entry)
    db.session.commit()
    vendor = db.session.get(Vendor, vendor_id)
    prod = db.session.get(Product, product_id)
    prod_label = prod.name if prod else "produce"
    if vendor and vendor.user_id:
        _notify_user(
            vendor.user_id,
            role="vendor",
            category="preorder_new",
            title="New pre-order request",
            body=f"{g.current_user.name} requested {prod_label} ({quantity} {prod.unit if prod else ''}) for {requested_for_date.isoformat()}.".strip(),
            vendor_id=vendor_id,
            metadata={"requested_for_date": requested_for_date.isoformat(), "quantity": quantity},
            phone=vendor.phone,
        )
    _notify_user(
        g.current_user.id,
        role="customer",
        category="preorder_booking",
        title="Pre-order booked",
        body=f"Sent to {vendor.name if vendor else 'vendor'}: {prod_label} ({quantity} {prod.unit if prod else ''}) for {requested_for_date.isoformat()}.".strip(),
        vendor_id=vendor_id,
        metadata={"requested_for_date": requested_for_date.isoformat(), "quantity": quantity},
        phone=g.current_user.phone,
    )
    return jsonify(req_entry.to_dict()), 201


@app.get("/api/demand")
@require_auth
@require_role("customer")
def list_my_demand_requests():
    """List the signed-in customer's submitted demand requests."""
    if g.current_user.buyer_profile is None:
        return jsonify({"error": "forbidden", "message": "customer profile required"}), 403
    requests_ = (
        DemandRequest.query.filter_by(buyer_id=g.current_user.buyer_profile.id)
        .order_by(DemandRequest.requested_for_date.desc(), DemandRequest.id.desc())
        .all()
    )
    return jsonify([r.to_dict() for r in requests_])


@app.get("/api/vendors/<int:vendor_id>/demand")
@require_auth
@require_role("vendor")
def get_vendor_demand(vendor_id):
    """Raw list of buyer requests for a given pickup date — what the
    vendor sees as incoming orders before they're turned into a
    consolidated procurement list.
    ---
    tags:
      - Demand
    parameters:
      - name: vendor_id
        in: path
        type: integer
        required: true
      - name: date
        in: query
        type: string
        required: false
        description: Pickup date, defaults to today. Format YYYY-MM-DD.
    responses:
      200:
        description: List of buyer demand requests
    """
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403
    try:
        target_date = parse_date(request.args.get("date"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    requests_ = DemandRequest.query.filter_by(
        vendor_id=vendor_id, requested_for_date=target_date
    ).all()
    return jsonify([r.to_dict() for r in requests_])


# ---------- Vendor catalog (vendor-specific product listings) ----------


@app.get("/api/vendors/<int:vendor_id>/catalog")
def get_vendor_catalog(vendor_id):
    """List a vendor's product catalog entries.
    ---
    tags:
      - Catalog
    parameters:
      - name: vendor_id
        in: path
        type: integer
        required: true
    responses:
      200:
        description: Vendor catalog items
      404:
        description: Vendor not found
    """
    vendor = db.session.get(Vendor, vendor_id)
    if vendor is None:
        return jsonify({"error": "vendor_not_found"}), 404
    items = VendorProduct.query.filter_by(vendor_id=vendor_id).all()
    return jsonify([i.to_dict() for i in items])


def _save_uploaded_image_file(uploaded, prefix: str):
    """Validate and persist a multipart image upload, returning ((url, local_name), None) or (None, err_resp)."""
    if not uploaded or not uploaded.filename:
        return None, (jsonify({"error": "file is required"}), 400)
    orig_name = secure_filename(uploaded.filename)
    ext = os.path.splitext(orig_name)[1].lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        return None, (jsonify({"error": "unsupported_image_type", "message": "Use JPG, PNG, or WEBP images"}), 400)
    content = uploaded.read()
    if len(content) == 0:
        return None, (jsonify({"error": "empty_file"}), 400)
    if len(content) > MAX_UPLOAD_BYTES:
        return None, (jsonify({"error": "file_too_large", "message": "Image must be 5 MB or smaller"}), 400)
    detected_mime = detect_image_magic_mime(content, allow_extra_formats=False)
    if not detected_mime:
        return None, (jsonify({"error": "unsupported_image_type", "message": "Invalid or corrupted JPG, PNG, or WEBP image file"}), 400)
    stored_name = f"{prefix}_{uuid4().hex[:12]}{ext}"
    saved = save_photo_bytes(
        content,
        stored_name,
        app.config["UPLOAD_FOLDER"],
        content_type=detected_mime,
    )
    return saved, None


@app.post("/api/vendors/<int:vendor_id>/catalog")
@require_auth
@require_role("vendor")
def upsert_vendor_product(vendor_id):
    """Create or update a vendor's product listing (JSON or multipart with image)."""
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403

    is_multipart = "file" in request.files or bool(request.form)
    if is_multipart:
        data = dict(request.form)
    else:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "JSON body is required"}), 400

    # Support optional inline product creation when product_name is provided without product_id
    raw_product_id = data.get("product_id")
    raw_product_name = str(data.get("product_name") or "").strip()
    if (raw_product_id is None or raw_product_id == "") and raw_product_name:
        resolved_prod, _created = _get_or_create_product(
            raw_product_name,
            unit=data.get("unit"),
            name_ta=data.get("name_ta"),
            name_hi=data.get("name_hi"),
        )
        product_id = resolved_prod.id
    else:
        if raw_product_id is None or raw_product_id == "" or data.get("price") is None or data.get("price") == "":
            return jsonify({"error": "product_id and price are required"}), 400
        try:
            product_id = parse_int(raw_product_id, "product_id")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    if data.get("price") is None or data.get("price") == "":
        return jsonify({"error": "product_id and price are required"}), 400

    try:
        price = parse_non_negative_number(data["price"], "price")
        stock = (
            parse_non_negative_number(data["stock"], "stock")
            if "stock" in data and data["stock"] is not None and data["stock"] != ""
            else None
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    if not db.session.get(Product, product_id):
        return jsonify({"error": "product_not_found", "message": "Product does not exist"}), 400

    uploaded_image_url = None
    if "file" in request.files and request.files["file"] and request.files["file"].filename:
        saved, err = _save_uploaded_image_file(request.files["file"], f"vendor_{vendor_id}_prod_{product_id}")
        if err:
            return err
        uploaded_image_url, _local_name = saved
    elif "image_url" in data:
        raw_img = str(data.get("image_url") or "").strip()
        if raw_img and not (raw_img.startswith("http://") or raw_img.startswith("https://") or raw_img.startswith("/api/uploads/")):
            return jsonify({"error": "invalid_image_url", "message": "Provide an HTTP or HTTPS image URL"}), 400
        uploaded_image_url = raw_img[:500] or None

    vp = VendorProduct.query.filter_by(
        vendor_id=vendor_id, product_id=product_id).first()
    if not vp:
        vp = VendorProduct(vendor_id=vendor_id,
                           product_id=product_id, price=price)
        db.session.add(vp)
    else:
        vp.price = price
    if "available" in data:
        raw_avail = data.get("available")
        if isinstance(raw_avail, str):
            vp.available = raw_avail.strip().lower() in {"1", "true", "yes", "on"}
        else:
            vp.available = bool(raw_avail)
    if stock is not None:
        vp.stock = stock
    if "file" in request.files and request.files["file"] and request.files["file"].filename:
        vp.image_url = uploaded_image_url
    elif "image_url" in data:
        vp.image_url = uploaded_image_url
    _auto_fill_listing_image_if_missing(vp, db.session.get(Product, product_id))
    db.session.commit()
    vendor_obj = db.session.get(Vendor, vendor_id)
    prod_obj = db.session.get(Product, product_id)
    prod_label = prod_obj.name if prod_obj else f"Product #{product_id}"
    unit_label = prod_obj.unit if prod_obj else "kg"
    avail_label = "Available" if vp.available else "Paused"
    stock_note = f" · Stock: {vp.stock} {unit_label}" if vp.stock is not None else ""
    _notify_vendor_and_followers(
        vendor_obj,
        category="catalog_update",
        title=f"{prod_label} · {avail_label}",
        vendor_body=f"{prod_label} saved at ₹{vp.price:.2f}/{unit_label} ({avail_label}{stock_note}).",
        customer_body=f"{vendor_obj.name if vendor_obj else 'Store'}: {prod_label} is ₹{vp.price:.2f}/{unit_label} ({avail_label}{stock_note}).",
        metadata={"product_id": product_id, "price": vp.price, "available": bool(vp.available)},
    )
    return jsonify(vp.to_dict()), 201


@app.post("/api/voice/transcribe")
@require_auth
def transcribe_voice():
    """Transcribe recorded market voice audio via Groq Whisper (English, Tamil, Hindi, Tanglish)."""
    if not is_groq_whisper_enabled():
        return jsonify({"error": "voice_unavailable", "message": "GROQ_API_KEY is not configured"}), 503

    uploaded = request.files.get("audio") or request.files.get("file")
    if not uploaded or not uploaded.filename:
        return jsonify({"error": "audio file is required"}), 400

    audio_bytes = uploaded.read()
    if not audio_bytes:
        return jsonify({"error": "empty_file"}), 400
    if len(audio_bytes) > 10 * 1024 * 1024:
        return jsonify({"error": "file_too_large", "message": "Audio must be 10 MB or smaller"}), 400
    detected_audio_mime = detect_audio_magic_mime(audio_bytes)
    if not detected_audio_mime:
        return jsonify({"error": "unsupported_audio_type", "message": "Invalid audio recording format"}), 400

    lang = (request.form.get("lang") or "").strip().lower() or None
    try:
        result = transcribe_audio_bytes(
            audio_bytes,
            filename=secure_filename(uploaded.filename) or "voice.webm",
            content_type=detected_audio_mime,
            lang=lang,
        )
    except Exception as exc:
        app.logger.warning("Groq Whisper transcription failed: %s", exc)
        return jsonify({"error": "transcription_failed", "message": str(exc)}), 502
    return jsonify(result)


@app.post("/api/vendors/<int:vendor_id>/chat-catalog")
@require_auth
@require_role("vendor")
def vendor_chat_catalog(vendor_id):
    """Parse natural chat/voice produce text (English, Tanglish, Tamil, Hindi) into catalog listings."""
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403

    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400

    apply_changes = bool(data.get("apply"))
    raw_items = data.get("items")
    message = str(data.get("message") or "").strip()
    ai_reply = None
    engine = "deterministic"

    if isinstance(raw_items, list) and apply_changes:
        parsed_items = [it for it in raw_items if isinstance(it, dict) and (it.get("name") or it.get("product_id"))]
    else:
        if not message:
            return jsonify({"error": "message is required"}), 400
        all_products = [p.to_dict() for p in Product.query.all()]
        vendor_catalog = [vp.to_dict() for vp in VendorProduct.query.filter_by(vendor_id=vendor_id).all()]
        parsed_items, ai_reply, engine = parse_vendor_catalog_message(message, all_products, vendor_catalog)

    if not parsed_items:
        return jsonify({
            "reply": "I couldn't recognize any produce items. Try e.g. 'thakkali 40 rs 20kg, vendakkai 50 rs 10kg, eggs 12 pcs'.",
            "items": [],
            "applied_count": 0,
            "engine": engine,
        })

    # Auto-fill retail market price whenever vendor omitted price and has no prior listing price.
    existing_vp_by_pid = {
        vp.product_id: vp for vp in VendorProduct.query.filter_by(vendor_id=vendor_id).all()
    }
    for it in parsed_items:
        if str(it.get("action") or "upsert").lower() != "upsert":
            continue
        if it.get("price") is None:
            pid = it.get("product_id")
            existing_vp = existing_vp_by_pid.get(int(pid)) if pid is not None else None
            if existing_vp and float(existing_vp.price or 0) > 0:
                it["price"] = float(existing_vp.price)
                it["price_source"] = "vendor_existing"
            else:
                try:
                    market_info = fetch_market_price(
                        str(it.get("name") or it.get("raw_name") or ""),
                        unit=it.get("unit") or "kg",
                        allow_live_web=not bool(app.config.get("TESTING")),
                    )
                    it["price"] = float(market_info["price"])
                    it["price_source"] = market_info["source"]
                except Exception:
                    pass

    if not apply_changes:
        summary = ", ".join(
            (f"[{it.get('action', 'upsert')}] " if it.get("action") in {"pause", "resume"} else "")
            + f"{it['name']}"
            + (f" ({it['name_ta']})" if it.get("name_ta") else "")
            + (f" ₹{it['price']}" if it.get("price") is not None else "")
            + (f" · {it['stock']} {it.get('unit', 'kg')}" if it.get("stock") is not None else "")
            for it in parsed_items
        )
        return jsonify({
            "reply": ai_reply or f"Understood {len(parsed_items)} item(s): {summary}. Review and add to your catalog.",
            "items": parsed_items,
            "applied_count": 0,
            "engine": engine,
        })

    vendor_obj = db.session.get(Vendor, vendor_id)
    try:
        stock_date = parse_date(data.get("date")) if data.get("date") else vendor_local_date(vendor_obj)
    except ValueError:
        stock_date = vendor_local_date(vendor_obj)

    saved_listings = []
    for it in parsed_items:
        action = str(it.get("action") or "upsert").lower()
        pid = it.get("product_id")
        if pid is not None:
            product = db.session.get(Product, int(pid))
            if product is None:
                product, _ = _get_or_create_product(
                    str(it.get("name") or it.get("raw_name") or ""),
                    unit=it.get("unit"),
                    category=it.get("category"),
                    name_ta=it.get("name_ta"),
                    name_hi=it.get("name_hi"),
                    common_spellings=it.get("common_spellings"),
                )
        else:
            product, _ = _get_or_create_product(
                str(it.get("name") or it.get("raw_name") or ""),
                unit=it.get("unit"),
                category=it.get("category"),
                name_ta=it.get("name_ta"),
                name_hi=it.get("name_hi"),
                common_spellings=it.get("common_spellings"),
            )

        vp = VendorProduct.query.filter_by(vendor_id=vendor_id, product_id=product.id).first()
        if action == "pause":
            if vp is not None:
                vp.available = False
                db.session.flush()
                saved_listings.append(vp.to_dict())
            continue
        if action == "resume":
            if vp is not None:
                vp.available = True
                db.session.flush()
                saved_listings.append(vp.to_dict())
            continue

        try:
            price = parse_non_negative_number(it.get("price") if it.get("price") is not None else (vp.price if vp else 0), "price")
            stock = (
                parse_non_negative_number(it["stock"], "stock")
                if it.get("stock") is not None and it.get("stock") != ""
                else None
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        if not vp:
            vp = VendorProduct(vendor_id=vendor_id, product_id=product.id, price=price, available=True)
            db.session.add(vp)
        else:
            vp.price = price
            vp.available = True
        _auto_fill_listing_image_if_missing(vp, product)
        if stock is not None:
            vp.stock = stock
            daily_row = DailyStock.query.filter_by(
                vendor_id=vendor_id, product_id=product.id, stock_date=stock_date
            ).first()
            if daily_row is None:
                daily_row = DailyStock(
                    vendor_id=vendor_id,
                    product_id=product.id,
                    stock_date=stock_date,
                    purchased_qty=stock,
                    unit_cost=0.0,
                    sold_qty=0.0,
                    unit_price=vp.price or 0.0,
                )
                db.session.add(daily_row)
            else:
                daily_row.purchased_qty = stock
                if vp.price:
                    daily_row.unit_price = vp.price
        db.session.flush()
        saved_listings.append(vp.to_dict())

    db.session.commit()
    summary_parts = [
        f"{row.get('product_name')} ({row.get('category', 'vegetable')}: {row.get('stock', 0)} {row.get('unit', 'kg')})"
        for row in saved_listings
    ]
    if saved_listings:
        preview_names = ", ".join(row.get("product_name") or "Item" for row in saved_listings[:4])
        _notify_vendor_and_followers(
            vendor_obj,
            category="catalog_update",
            title=f"Catalog updated · {len(saved_listings)} item(s)",
            vendor_body=f"Updated {len(saved_listings)} item(s): {', '.join(summary_parts)}.",
            customer_body=f"{vendor_obj.name if vendor_obj else 'Store'} updated catalog: {preview_names}" + ("…" if len(saved_listings) > 4 else ""),
            metadata={"applied_count": len(saved_listings), "stock_date": stock_date.isoformat()},
        )
    return jsonify({
        "reply": f"Updated {len(saved_listings)} product(s): {', '.join(summary_parts)}." if saved_listings else "Updated 0 product(s).",
        "items": saved_listings,
        "products": [p.to_dict() for p in Product.query.order_by(Product.name.asc(), Product.id.asc()).all()],
        "applied_count": len(saved_listings),
        "stock_date": stock_date.isoformat(),
        "engine": engine,
    }), 201


@app.post("/api/vendors/<int:vendor_id>/vision-scan")
@require_auth
@require_role("vendor")
def vendor_vision_scan(vendor_id):
    """Scan a snapped vegetable photo or mandi wholesale bill with Gemini Vision."""
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403
    if not is_vision_enabled():
        return jsonify({
            "error": "vision_unavailable",
            "message": "Set GEMINI_API_KEY to enable AI camera & mandi bill scanning.",
        }), 503

    mode = "auto"
    save_photo = True
    image_bytes = b""
    mime_type = "image/jpeg"
    scanned_image_url = None

    if "file" in request.files and request.files["file"] and request.files["file"].filename:
        uploaded = request.files["file"]
        mode = (request.form.get("mode") or "auto").strip().lower()
        save_photo = str(request.form.get("save_photo", "true")).strip().lower() not in {"0", "false", "no"}
        orig_name = secure_filename(uploaded.filename or "photo.jpg")
        ext = os.path.splitext(orig_name)[1].lower()
        raw_mime = (uploaded.mimetype or "").strip().lower()
        ext_map = {
            "image/jpeg": ".jpg",
            "image/jpg": ".jpg",
            "image/png": ".png",
            "image/webp": ".webp",
            "image/heic": ".heic",
            "image/heif": ".heif",
        }
        vision_exts = ALLOWED_IMAGE_EXTENSIONS | {".heic", ".heif", ".jfif", ".bmp"}
        if not ext and raw_mime in ext_map:
            ext = ext_map[raw_mime]
        elif not ext and (not raw_mime or raw_mime.startswith("image/") or raw_mime == "application/octet-stream"):
            ext = ".jpg"
        if ext not in vision_exts:
            return jsonify({"error": "unsupported_image_type", "message": "Use JPG, PNG, WEBP, or phone camera images"}), 400
        image_bytes = uploaded.read()
        if not image_bytes:
            return jsonify({"error": "empty_file"}), 400
        if len(image_bytes) > MAX_UPLOAD_BYTES:
            return jsonify({"error": "file_too_large", "message": "Image must be 5 MB or smaller"}), 400
        detected_mime = detect_image_magic_mime(image_bytes, allow_extra_formats=True)
        if not detected_mime:
            return jsonify({"error": "unsupported_image_type", "message": "Invalid or corrupted image file"}), 400
        mime_type = detected_mime
        if save_photo:
            save_ext = ext if ext in ALLOWED_IMAGE_EXTENSIONS else ".jpg"
            stored_name = f"vision_{vendor_id}_{uuid4().hex[:12]}{save_ext}"
            scanned_image_url, _local_name = save_photo_bytes(
                image_bytes,
                stored_name,
                app.config["UPLOAD_FOLDER"],
                content_type=mime_type,
            )
    else:
        import base64
        data = request.get_json(silent=True) or {}
        if not isinstance(data, dict) or not data.get("image_base64"):
            return jsonify({"error": "file or image_base64 is required"}), 400
        mode = str(data.get("mode") or "auto").strip().lower()
        try:
            b64_payload = str(data["image_base64"]).split(",")[-1]
            image_bytes = base64.b64decode(b64_payload, validate=True)
        except Exception:
            return jsonify({"error": "invalid_base64"}), 400
        if len(image_bytes) > MAX_UPLOAD_BYTES:
            return jsonify({"error": "file_too_large", "message": "Image must be 5 MB or smaller"}), 400
        detected_mime = detect_image_magic_mime(image_bytes, allow_extra_formats=True)
        if not detected_mime:
            return jsonify({"error": "unsupported_image_type", "message": "Invalid or corrupted image payload"}), 400
        mime_type = detected_mime

    all_products = [p.to_dict() for p in Product.query.all()]
    vendor_catalog = [vp.to_dict() for vp in VendorProduct.query.filter_by(vendor_id=vendor_id).all()]
    try:
        scanned = scan_produce_or_bill_image(
            image_bytes,
            mime_type=mime_type,
            mode=mode,
            existing_products=all_products,
            vendor_catalog=vendor_catalog,
        )
    except RuntimeError as exc:
        if str(exc) == "vision_unavailable":
            return jsonify({"error": "vision_unavailable", "message": "Set GEMINI_API_KEY to enable AI scanning."}), 503
        return jsonify({"error": "vision_scan_failed", "message": str(exc)}), 502
    except Exception as exc:
        app.logger.warning("Gemini Vision scan failed: %s", exc)
        return jsonify({"error": "vision_scan_failed", "message": str(exc)}), 502

    scanned["scanned_image_url"] = scanned_image_url
    scanned["storage"] = get_storage_status()
    return jsonify(scanned)


@app.post("/api/vendors/<int:vendor_id>/vision-apply")
@require_auth
@require_role("vendor")
def vendor_vision_apply(vendor_id):
    """Apply confirmed Gemini Vision items into VendorProduct catalog and/or DailyStock."""
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400

    target = str(data.get("target") or "catalog").strip().lower()
    if target not in {"catalog", "stock", "both"}:
        return jsonify({"error": "invalid_target", "message": "target must be catalog, stock, or both"}), 400

    raw_items = data.get("items")
    if not isinstance(raw_items, list) or len(raw_items) == 0:
        return jsonify({"error": "items must be a non-empty list"}), 400

    try:
        stock_date = parse_date(data.get("stock_date")) if data.get("stock_date") else vendor_local_date(g.current_user.vendor_profile)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    scanned_image_url = str(data.get("scanned_image_url") or "").strip()
    if scanned_image_url and not (
        scanned_image_url.startswith("http://")
        or scanned_image_url.startswith("https://")
        or scanned_image_url.startswith("/api/uploads/")
    ):
        scanned_image_url = ""

    saved_catalog = []
    saved_stock = []
    for it in raw_items:
        if not isinstance(it, dict):
            continue
        raw_name = str(it.get("name") or it.get("raw_name") or "").strip()
        pid = it.get("product_id")
        if not raw_name and pid is None:
            continue

        if pid is not None:
            product = db.session.get(Product, int(pid))
            if product is None and raw_name:
                product, _ = _get_or_create_product(
                    raw_name,
                    unit=it.get("unit"),
                    name_ta=it.get("name_ta"),
                    name_hi=it.get("name_hi"),
                    common_spellings=it.get("common_spellings"),
                )
        else:
            product, _ = _get_or_create_product(
                raw_name,
                unit=it.get("unit"),
                name_ta=it.get("name_ta"),
                name_hi=it.get("name_hi"),
                common_spellings=it.get("common_spellings"),
            )
        if product is None:
            continue

        try:
            qty_raw = it.get("stock") if it.get("stock") is not None else it.get("quantity")
            qty_val = parse_non_negative_number(qty_raw, "quantity") if qty_raw not in (None, "") else 0.0
            price_val = parse_non_negative_number(it.get("price") if it.get("price") is not None else 0.0, "price")
            cost_val = parse_non_negative_number(it.get("unit_cost") if it.get("unit_cost") is not None else 0.0, "unit_cost")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        item_img = str(it.get("image_url") or scanned_image_url or "").strip()
        if item_img and not (
            item_img.startswith("http://")
            or item_img.startswith("https://")
            or item_img.startswith("/api/uploads/")
        ):
            item_img = ""

        if target in {"catalog", "both"}:
            vp = VendorProduct.query.filter_by(vendor_id=vendor_id, product_id=product.id).first()
            if not vp:
                vp = VendorProduct(
                    vendor_id=vendor_id,
                    product_id=product.id,
                    price=price_val,
                    stock=qty_val,
                    available=True,
                    image_url=item_img or None,
                )
                db.session.add(vp)
            else:
                if price_val > 0 or vp.price == 0:
                    vp.price = price_val
                if qty_val > 0:
                    vp.stock = round(float(vp.stock or 0) + qty_val, 2)
                vp.available = True
                if item_img and not vp.image_url:
                    vp.image_url = item_img
            _auto_fill_listing_image_if_missing(vp, product)
            db.session.flush()
            saved_catalog.append(vp.to_dict())

        if target in {"stock", "both"}:
            entry = DailyStock.query.filter_by(
                vendor_id=vendor_id,
                product_id=product.id,
                stock_date=stock_date,
            ).first()
            if not entry:
                entry = DailyStock(
                    vendor_id=vendor_id,
                    product_id=product.id,
                    stock_date=stock_date,
                    purchased_qty=qty_val,
                    unit_cost=cost_val,
                    sold_qty=0,
                    unit_price=price_val,
                )
                db.session.add(entry)
            else:
                entry.purchased_qty = round(float(entry.purchased_qty or 0) + qty_val, 2)
                if cost_val > 0:
                    entry.unit_cost = cost_val
                if price_val > 0:
                    entry.unit_price = price_val
            if target == "stock":
                vp = VendorProduct.query.filter_by(vendor_id=vendor_id, product_id=product.id).first()
                if vp and qty_val > 0:
                    vp.stock = round(float(vp.stock or 0) + qty_val, 2)
            db.session.flush()
            saved_stock.append(entry.to_dict())

    db.session.commit()
    applied_total = max(len(saved_catalog), len(saved_stock))
    if applied_total > 0:
        vendor_obj = db.session.get(Vendor, vendor_id)
        item_names = ", ".join(
            row.get("product_name") or "Item" for row in (saved_catalog or saved_stock)[:4]
        )
        _notify_vendor_and_followers(
            vendor_obj,
            category="catalog_update",
            title=f"Fresh produce updated · {applied_total} item(s)",
            vendor_body=f"Applied {applied_total} item(s) to {target}: {item_names}.",
            customer_body=f"{vendor_obj.name if vendor_obj else 'Store'} added fresh produce updates: {item_names}.",
            metadata={"applied_count": applied_total, "target": target},
        )
    return jsonify({
        "target": target,
        "applied_count": applied_total,
        "catalog_items": saved_catalog,
        "stock_entries": saved_stock,
        "stock_date": stock_date.isoformat(),
    }), 201


@app.post("/api/customer/chat-order")
@require_auth
@require_role("customer")
def customer_chat_order():
    """Parse customer natural chat/voice shopping text against a vendor's live catalog."""
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400
    message = str(data.get("message") or "").strip()
    if not message:
        return jsonify({"error": "message is required"}), 400

    vendor_id = data.get("vendor_id")
    if vendor_id is not None and vendor_id != "":
        try:
            vendor_id = parse_int(vendor_id, "vendor_id")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        if not db.session.get(Vendor, vendor_id):
            return jsonify({"error": "vendor_not_found"}), 404
        vendor_catalog = [vp.to_dict() for vp in VendorProduct.query.filter_by(vendor_id=vendor_id).all()]
    else:
        vendor_catalog = []

    all_products = [p.to_dict() for p in Product.query.all()]
    parsed = parse_customer_order_message(message, vendor_catalog, all_products)

    if parsed["intent"] == "cancel_last_order" and g.current_user.buyer_profile is not None:
        recent = (
            Order.query.filter(
                Order.buyer_id == g.current_user.buyer_profile.id,
                Order.status.in_(["pending", "accepted"]),
            )
            .order_by(Order.created_at.desc(), Order.id.desc())
            .first()
        )
        if recent is not None:
            recent.status = "cancelled"
            recent.delivery_stage = "cancelled"
            recent.tracking_note = "Cancelled by customer via chat"
            recent.tracking_updated_at = datetime.now(timezone.utc)
            _restore_cancelled_order_stock(recent)
            _ensure_order_tracking_code(recent)
            _record_order_event(
                recent.id,
                "cancelled",
                f"Order #{recent.id} cancelled",
                "Cancelled by customer via chat.",
                actor_role="customer",
            )
            db.session.commit()
            vendor = db.session.get(Vendor, recent.vendor_id)
            vendor_name = vendor.name if vendor else None
            track_url = _order_tracking_url(recent)
            if vendor and vendor.user_id:
                _notify_user(
                    vendor.user_id,
                    role="vendor",
                    category="order_cancelled",
                    title=f"Order #{recent.id} cancelled",
                    body=f"{g.current_user.name} cancelled Order #{recent.id} via chat.",
                    order_id=recent.id,
                    vendor_id=recent.vendor_id,
                    metadata={"status": "cancelled"},
                    phone=vendor.phone,
                    vendor_name=vendor_name,
                    tracking_code=recent.tracking_code,
                    tracking_url=track_url,
                )
            _notify_user(
                g.current_user.id,
                role="customer",
                category="order_cancelled",
                title=f"Order #{recent.id} cancelled",
                body=f"Your cancellation for Order #{recent.id} with {vendor_name or 'vendor'} is confirmed.",
                order_id=recent.id,
                vendor_id=recent.vendor_id,
                metadata={"status": "cancelled"},
                phone=g.current_user.phone,
                vendor_name=vendor_name,
                tracking_code=recent.tracking_code,
                tracking_url=track_url,
            )
            return jsonify({
                "intent": "cancel_last_order",
                "reply": f"Cancelled your recent order #{recent.id}.",
                "cancelled_order_id": recent.id,
                "matched_items": [],
                "unmatched_items": [],
                "engine": parsed.get("engine", "deterministic"),
            })
        return jsonify({
            "intent": "cancel_last_order",
            "reply": "You have no pending or accepted orders to cancel.",
            "matched_items": [],
            "unmatched_items": [],
            "engine": parsed.get("engine", "deterministic"),
        })

    matched = parsed["matched_items"]
    unmatched = parsed["unmatched_items"]
    avail_count = sum(1 for m in matched if m["available_now"] and m.get("action") != "remove")
    remove_count = sum(1 for m in matched if m.get("action") == "remove")
    preorder_count = sum(1 for m in matched if not m["available_now"] and m["product_id"] is not None and m.get("action") != "remove")

    if parsed.get("reply"):
        reply = parsed["reply"]
    elif not matched:
        reply = "I couldn't match any items from your message. Try e.g. 'thakkali 2kg, vendakkai 1kg, kothamalli 1 bunch'."
    else:
        parts = []
        if avail_count:
            parts.append(f"{avail_count} item(s) ready for your cart")
        if remove_count:
            parts.append(f"{remove_count} item(s) to remove from cart")
        if preorder_count:
            parts.append(f"{preorder_count} item(s) ready for tomorrow's pre-order")
        if unmatched:
            parts.append(f"{len(unmatched)} unrecognized")
        reply = "Found " + ", ".join(parts) + "."

    return jsonify({
        "intent": parsed["intent"],
        "reply": reply,
        "matched_items": matched,
        "unmatched_items": unmatched,
        "engine": parsed.get("engine", "deterministic"),
    })


# ---------- Orders ----------


@app.post("/api/orders")
@require_auth
@require_role("customer")
def create_order():
    """Create a customer order for a vendor.
    ---
    tags:
      - Orders
    responses:
      201:
        description: Order created
      400:
        description: Validation or stock error
    """
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400
    required = ["vendor_id", "items"]
    if not all(k in data for k in required):
        return jsonify({"error": f"required fields: {required}"}), 400
    try:
        vendor_id = parse_int(data["vendor_id"], "vendor_id")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if g.current_user.buyer_profile is None:
        return jsonify({"error": "forbidden", "message": "customer profile required"}), 403
    buyer_id = g.current_user.buyer_profile.id
    mode = data.get("mode", "pickup")
    if mode not in {"pickup", "delivery"}:
        return jsonify({"error": "invalid_mode", "message": "mode must be pickup or delivery"}), 400
    if not db.session.get(Vendor, vendor_id):
        return jsonify({"error": "vendor_not_found"}), 400
    items = data["items"]
    if not isinstance(items, list) or len(items) == 0:
        return jsonify({"error": "items must be a non-empty list"}), 400

    total = 0.0
    order_items = []
    stock_updates = []
    for it in items:
        if not isinstance(it, dict):
            return jsonify({"error": "each item must be an object"}), 400
        try:
            pid = parse_int(it.get("product_id"), "product_id")
            qty = parse_positive_number(it.get("quantity"), "quantity")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        vp = (
            VendorProduct.query.filter_by(vendor_id=vendor_id, product_id=pid)
            .with_for_update()
            .first()
        )
        if not vp or not vp.available:
            return jsonify({"error": "product_unavailable", "product_id": pid}), 400
        if vp.stock is not None and vp.stock > 0:
            if qty > vp.stock:
                return jsonify({
                    "error": "insufficient_stock",
                    "product_id": pid,
                    "available_stock": vp.stock,
                }), 400
            stock_updates.append((vp, qty))
        unit_price = float(vp.price)
        total += unit_price * qty
        order_items.append(
            {"product_id": pid, "quantity": qty, "unit_price": unit_price})

    for vp, qty in stock_updates:
        vp.stock = round(vp.stock - qty, 2)

    raw_note_parts = []
    payment_mode_pref = str(data.get("payment_mode") or "").strip()
    if payment_mode_pref:
        raw_note_parts.append(f"Pay: {payment_mode_pref}")
    pickup_slot = str(data.get("pickup_slot") or "").strip()
    if pickup_slot and mode == "pickup":
        raw_note_parts.append(f"Slot: {pickup_slot}")
    delivery_address = str(data.get("delivery_address") or "").strip()
    if delivery_address and mode == "delivery":
        raw_note_parts.append(f"Addr: {delivery_address}")
    contact_phone = str(data.get("contact_phone") or "").strip()
    if contact_phone:
        raw_note_parts.append(f"Ph: {contact_phone}")
    custom_note = str(data.get("note") or data.get("tracking_note") or "").strip()
    if custom_note:
        raw_note_parts.append(custom_note)
    order_tracking_note = (" · ".join(raw_note_parts))[:240] or None

    order = Order(
        vendor_id=vendor_id,
        buyer_id=buyer_id,
        total_amount=round(total, 2),
        mode=mode,
        status="pending",
        delivery_stage="placed",
        tracking_code=f"VV{secrets.token_hex(4).upper()}",
        tracking_note=order_tracking_note,
        tracking_updated_at=datetime.now(timezone.utc),
    )
    db.session.add(order)
    db.session.flush()

    for oi in order_items:
        oitem = OrderItem(
            order_id=order.id, product_id=oi["product_id"], quantity=oi["quantity"], unit_price=oi["unit_price"])
        db.session.add(oitem)
    db.session.flush()

    items_summary = format_order_items_summary(order.items)
    event_desc = f"{items_summary} · Total ₹{round(total, 2):.2f}"
    if order_tracking_note:
        event_desc = f"{event_desc} · {order_tracking_note}"
    _record_order_event(
        order.id,
        "placed",
        f"Order #{order.id} placed ({mode})",
        event_desc,
        actor_role="customer",
    )
    db.session.commit()

    vendor = db.session.get(Vendor, vendor_id)
    vendor_name = vendor.name if vendor else None
    track_url = _order_tracking_url(order)
    if vendor and vendor.user_id:
        _notify_user(
            vendor.user_id,
            role="vendor",
            category="order_new",
            title=f"New order #{order.id} ({mode})",
            body=f"{g.current_user.name} ordered {items_summary} · ₹{round(total, 2):.2f}.",
            order_id=order.id,
            vendor_id=vendor_id,
            metadata={"mode": mode, "total_amount": round(total, 2), "item_count": len(order_items)},
            phone=vendor.phone,
            vendor_name=vendor_name,
            tracking_code=order.tracking_code,
            tracking_url=track_url,
        )
    _notify_user(
        g.current_user.id,
        role="customer",
        category="order_booking",
        title=f"Booking confirmed · Order #{order.id}",
        body=f"Order sent to {vendor_name or 'vendor'} ({mode}): {items_summary} · Total ₹{round(total, 2):.2f}. Waiting for vendor confirmation.",
        order_id=order.id,
        vendor_id=vendor_id,
        metadata={"mode": mode, "total_amount": round(total, 2), "status": "pending"},
        phone=g.current_user.phone,
        vendor_name=vendor_name,
        tracking_code=order.tracking_code,
        tracking_url=track_url,
    )
    return jsonify(_serialize_order_with_tracking(order, viewer_role="customer")), 201


@app.get("/api/orders")
@require_auth
def list_my_orders():
    """List orders for the signed-in user (customer's own orders or vendor's orders)."""
    user = g.current_user
    if user.role == "customer":
        if user.buyer_profile is None:
            return jsonify({"error": "forbidden", "message": "customer profile required"}), 403
        orders = (
            Order.query.filter_by(buyer_id=user.buyer_profile.id)
            .order_by(Order.created_at.desc())
            .all()
        )
        return jsonify([_serialize_order_with_tracking(o, viewer_role="customer") for o in orders])
    if user.role == "vendor" and user.vendor_profile is not None:
        orders = (
            Order.query.filter_by(vendor_id=user.vendor_profile.id)
            .order_by(Order.created_at.desc())
            .all()
        )
        return jsonify([_serialize_order_with_tracking(o, viewer_role="vendor") for o in orders])
    return jsonify({"error": "forbidden"}), 403


@app.get("/api/vendors/<int:vendor_id>/orders")
@require_auth
@require_role("vendor")
def list_vendor_orders(vendor_id):
    """List orders placed with a vendor (supports optional ?page=&per_page=).
    ---
    tags:
      - Orders
    """
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403
    query = Order.query.filter_by(vendor_id=vendor_id).order_by(Order.created_at.desc())
    result, err = paginate_query(query)
    if err:
        return err
    if isinstance(result, dict) and "items" in result:
        raw_orders = Order.query.filter_by(vendor_id=vendor_id).order_by(Order.created_at.desc()).offset((result["page"] - 1) * result["per_page"]).limit(result["per_page"]).all()
        result["items"] = [_serialize_order_with_tracking(o, viewer_role="vendor") for o in raw_orders]
        return jsonify(result)
    orders = query.all()
    return jsonify([_serialize_order_with_tracking(o, viewer_role="vendor") for o in orders])


@app.patch("/api/orders/<int:order_id>/status")
@require_auth
def update_order_status(order_id):
    """Update an order's status (vendor transitions or customer cancel).
    ---
    tags:
      - Orders
    """
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400
    new_status = data.get("status")
    if not new_status:
        return jsonify({"error": "status is required"}), 400
    allowed_statuses = {"pending", "accepted", "fulfilled", "cancelled"}
    if new_status not in allowed_statuses:
        return jsonify({"error": "invalid_status", "message": "status is not allowed"}), 400
    order = db.session.query(Order).filter_by(id=order_id).with_for_update().first()
    if order is None:
        return jsonify({"error": "order_not_found"}), 404
    user = g.current_user if hasattr(g, "current_user") else None
    if user and user.role == "vendor":
        if user.vendor_profile is None or user.vendor_profile.id != order.vendor_id:
            return jsonify({"error": "forbidden"}), 403
        if order.status == "cancelled":
            return jsonify({"error": "invalid_transition"}), 400
        if order.status == "pending" and new_status not in {"accepted", "cancelled"}:
            return jsonify({"error": "invalid_transition"}), 400
        if order.status == "accepted" and new_status not in {"fulfilled", "cancelled"}:
            return jsonify({"error": "invalid_transition"}), 400
        if order.status == "fulfilled":
            return jsonify({"error": "invalid_transition"}), 400
        was_fulfilled = order.status == "fulfilled"
        order.status = new_status
        _ensure_order_tracking_code(order)
        order.tracking_updated_at = datetime.now(timezone.utc)
        if new_status == "accepted":
            order.delivery_stage = "accepted"
            _record_order_event(order.id, "accepted", f"Order #{order.id} accepted", "Vendor confirmed your order.", actor_role="vendor")
        elif new_status == "cancelled":
            order.delivery_stage = "cancelled"
            _restore_cancelled_order_stock(order)
            _record_order_event(order.id, "cancelled", f"Order #{order.id} cancelled", "Cancelled by vendor.", actor_role="vendor")
        elif new_status == "fulfilled" and not was_fulfilled:
            order.delivery_stage = "delivered"
            payment_mode = data.get("payment_mode")
            _apply_order_fulfillment(order, payment_mode=payment_mode)
            _record_order_event(
                order.id,
                "delivered",
                f"Order #{order.id} delivered",
                f"Completed ({order.mode})" + (f" · Paid via {payment_mode.upper()}" if payment_mode in {"upi", "cash"} else ""),
                actor_role="vendor",
            )
    elif user and user.role == "customer":
        if order.buyer_id is None:
            return jsonify({"error": "buyer_not_set"}), 403
        buyer = order.buyer
        if not buyer or buyer.user_id != user.id or new_status != "cancelled":
            return jsonify({"error": "forbidden"}), 403
        if order.status in {"fulfilled", "cancelled"}:
            return jsonify({"error": "invalid_transition"}), 400
        order.status = "cancelled"
        order.delivery_stage = "cancelled"
        order.tracking_updated_at = datetime.now(timezone.utc)
        _restore_cancelled_order_stock(order)
        _ensure_order_tracking_code(order)
        _record_order_event(order.id, "cancelled", f"Order #{order.id} cancelled", "Cancelled by customer.", actor_role="customer")
    else:
        return jsonify({"error": "authorization_required"}), 401

    db.session.commit()
    vendor = db.session.get(Vendor, order.vendor_id)
    vendor_name = vendor.name if vendor else "vendor"
    track_url = _order_tracking_url(order)
    payment_mode = data.get("payment_mode") if new_status == "fulfilled" else None

    if user and user.role == "vendor":
        buyer_uid = order.buyer.user_id if order.buyer else None
        buyer_phone = order.buyer.phone if order.buyer else None
        buyer_name = order.buyer.name if order.buyer else "Customer"
        if order.status == "accepted":
            if buyer_uid:
                _notify_user(
                    buyer_uid,
                    role="customer",
                    category="order_accepted",
                    title=f"Order #{order.id} accepted",
                    body=f"{vendor_name} accepted your {order.mode} order (₹{order.total_amount:.2f}) and is preparing it.",
                    order_id=order.id,
                    vendor_id=order.vendor_id,
                    metadata={"status": "accepted", "total_amount": order.total_amount},
                    phone=buyer_phone,
                    vendor_name=vendor_name,
                    tracking_code=order.tracking_code,
                    tracking_url=track_url,
                )
            if vendor and vendor.user_id:
                _notify_user(
                    vendor.user_id,
                    role="vendor",
                    category="order_accepted",
                    title=f"Order #{order.id} accepted",
                    body=f"You accepted {buyer_name}'s {order.mode} order (₹{order.total_amount:.2f}).",
                    order_id=order.id,
                    vendor_id=order.vendor_id,
                    metadata={"status": "accepted", "total_amount": order.total_amount},
                    phone=vendor.phone,
                    vendor_name=vendor_name,
                    tracking_code=order.tracking_code,
                    tracking_url=track_url,
                )
        elif order.status == "fulfilled":
            if buyer_uid:
                _notify_user(
                    buyer_uid,
                    role="customer",
                    category="order_delivered",
                    title=f"Order #{order.id} delivered",
                    body=f"Your order #{order.id} with {vendor_name} is complete ({order.mode}). Thank you for shopping!",
                    order_id=order.id,
                    vendor_id=order.vendor_id,
                    metadata={"status": "fulfilled", "total_amount": order.total_amount},
                    phone=buyer_phone,
                    vendor_name=vendor_name,
                    tracking_code=order.tracking_code,
                    tracking_url=track_url,
                )
            if vendor and vendor.user_id:
                _notify_user(
                    vendor.user_id,
                    role="vendor",
                    category="order_delivered",
                    title=f"Order #{order.id} delivered",
                    body=f"Completed {order.mode} order #{order.id} for {buyer_name} (₹{order.total_amount:.2f}).",
                    order_id=order.id,
                    vendor_id=order.vendor_id,
                    metadata={"status": "fulfilled", "total_amount": order.total_amount},
                    phone=vendor.phone,
                    vendor_name=vendor_name,
                    tracking_code=order.tracking_code,
                    tracking_url=track_url,
                )
            if payment_mode in {"upi", "cash"} and order.total_amount > 0:
                if buyer_uid:
                    _notify_user(
                        buyer_uid,
                        role="customer",
                        category="payment",
                        title=f"Payment receipt · Order #{order.id}",
                        body=f"Payment of ₹{order.total_amount:.2f} via {payment_mode.upper()} confirmed by {vendor_name}.",
                        order_id=order.id,
                        vendor_id=order.vendor_id,
                        metadata={"amount": order.total_amount, "payment_mode": payment_mode},
                        phone=buyer_phone,
                        vendor_name=vendor_name,
                        tracking_code=order.tracking_code,
                        tracking_url=track_url,
                    )
                if vendor and vendor.user_id:
                    _notify_user(
                        vendor.user_id,
                        role="vendor",
                        category="payment",
                        title=f"Payment received · Order #{order.id}",
                        body=f"Recorded ₹{order.total_amount:.2f} via {payment_mode.upper()} from {buyer_name}.",
                        order_id=order.id,
                        vendor_id=order.vendor_id,
                        metadata={"amount": order.total_amount, "payment_mode": payment_mode},
                        phone=vendor.phone,
                        vendor_name=vendor_name,
                        tracking_code=order.tracking_code,
                        tracking_url=track_url,
                    )
        elif order.status == "cancelled":
            if buyer_uid:
                _notify_user(
                    buyer_uid,
                    role="customer",
                    category="order_cancelled",
                    title=f"Order #{order.id} cancelled",
                    body=f"Order #{order.id} was cancelled by {vendor_name}.",
                    order_id=order.id,
                    vendor_id=order.vendor_id,
                    metadata={"status": "cancelled"},
                    phone=buyer_phone,
                    vendor_name=vendor_name,
                    tracking_code=order.tracking_code,
                    tracking_url=track_url,
                )
            if vendor and vendor.user_id:
                _notify_user(
                    vendor.user_id,
                    role="vendor",
                    category="order_cancelled",
                    title=f"Order #{order.id} cancelled",
                    body=f"Cancelled Order #{order.id} ({buyer_name}).",
                    order_id=order.id,
                    vendor_id=order.vendor_id,
                    metadata={"status": "cancelled"},
                    phone=vendor.phone,
                    vendor_name=vendor_name,
                    tracking_code=order.tracking_code,
                    tracking_url=track_url,
                )
    elif user and user.role == "customer":
        if vendor and vendor.user_id:
            _notify_user(
                vendor.user_id,
                role="vendor",
                category="order_cancelled",
                title=f"Order #{order.id} cancelled",
                body=f"{g.current_user.name} cancelled Order #{order.id}.",
                order_id=order.id,
                vendor_id=order.vendor_id,
                metadata={"status": "cancelled"},
                phone=vendor.phone,
                vendor_name=vendor_name,
                tracking_code=order.tracking_code,
                tracking_url=track_url,
            )
        _notify_user(
            user.id,
            role="customer",
            category="order_cancelled",
            title=f"Order #{order.id} cancelled",
            body=f"Your cancellation for Order #{order.id} with {vendor_name} is confirmed.",
            order_id=order.id,
            vendor_id=order.vendor_id,
            metadata={"status": "cancelled"},
            phone=user.phone,
            vendor_name=vendor_name,
            tracking_code=order.tracking_code,
            tracking_url=track_url,
        )
    return jsonify(_serialize_order_with_tracking(order, viewer_role=user.role if user else "customer"))


@app.patch("/api/orders/<int:order_id>/tracking")
@require_auth
@require_role("vendor")
def update_order_tracking(order_id):
    """Update granular delivery tracking stage & note, notifying customer with live tracking URL."""
    order = db.session.get(Order, order_id)
    if order is None:
        return jsonify({"error": "order_not_found"}), 404
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != order.vendor_id:
        return jsonify({"error": "forbidden"}), 403
    if order.status == "cancelled":
        return jsonify({"error": "invalid_transition", "message": "Cannot update tracking on cancelled order"}), 400

    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400
    stage = str(data.get("stage") or "").strip().lower()
    allowed_stages = {"accepted", "packing", "out_for_delivery", "ready_for_pickup", "delivered"}
    if stage not in allowed_stages:
        return jsonify({"error": "invalid_stage", "message": f"stage must be one of {sorted(allowed_stages)}"}), 400

    note = str(data.get("note") or "").strip()[:240] or None
    payment_mode = data.get("payment_mode")

    _ensure_order_tracking_code(order)
    order.delivery_stage = stage
    if note is not None:
        order.tracking_note = note
    order.tracking_updated_at = datetime.now(timezone.utc)

    was_fulfilled = order.status == "fulfilled"
    if order.status == "pending" and stage != "delivered":
        order.status = "accepted"
    elif stage == "delivered" and not was_fulfilled:
        order.status = "fulfilled"
        _apply_order_fulfillment(order, payment_mode=payment_mode)

    stage_titles = {
        "accepted": f"Order #{order.id} accepted",
        "packing": f"Packing Order #{order.id}",
        "out_for_delivery": f"Order #{order.id} out for delivery",
        "ready_for_pickup": f"Order #{order.id} ready for pickup",
        "delivered": f"Order #{order.id} delivered",
    }
    stage_bodies = {
        "accepted": "Vendor accepted your order and will start packing soon.",
        "packing": "Your fresh produce is being packed now.",
        "out_for_delivery": "Your order is on the way for delivery!",
        "ready_for_pickup": "Your order is packed and ready at the stall for pickup.",
        "delivered": f"Order #{order.id} completed. Thank you!",
    }
    title = stage_titles[stage]
    desc = note or stage_bodies[stage]
    _record_order_event(order.id, stage, title, desc, actor_role="vendor")
    db.session.commit()

    vendor = db.session.get(Vendor, order.vendor_id)
    vendor_name = vendor.name if vendor else "Vendor"
    track_url = _order_tracking_url(order)
    notif_cat = "order_delivered" if stage == "delivered" else "delivery_update"
    if order.buyer and order.buyer.user_id:
        _notify_user(
            order.buyer.user_id,
            role="customer",
            category=notif_cat,
            title=title,
            body=f"{vendor_name}: {desc}",
            order_id=order.id,
            vendor_id=order.vendor_id,
            metadata={"stage": stage, "status": order.status},
            phone=order.buyer.phone,
            vendor_name=vendor_name,
            tracking_code=order.tracking_code,
            tracking_url=track_url,
        )
        if stage == "delivered" and not was_fulfilled and payment_mode in {"upi", "cash"} and order.total_amount > 0:
            _notify_user(
                order.buyer.user_id,
                role="customer",
                category="payment",
                title=f"Payment receipt · Order #{order.id}",
                body=f"Payment of ₹{order.total_amount:.2f} via {payment_mode.upper()} confirmed by {vendor_name}.",
                order_id=order.id,
                vendor_id=order.vendor_id,
                metadata={"amount": order.total_amount, "payment_mode": payment_mode},
                phone=order.buyer.phone,
                vendor_name=vendor_name,
                tracking_code=order.tracking_code,
                tracking_url=track_url,
            )
    if vendor and vendor.user_id:
        _notify_user(
            vendor.user_id,
            role="vendor",
            category=notif_cat,
            title=title,
            body=f"Order #{order.id} stage updated: {desc}",
            order_id=order.id,
            vendor_id=order.vendor_id,
            metadata={"stage": stage, "status": order.status},
            phone=vendor.phone,
            vendor_name=vendor_name,
            tracking_code=order.tracking_code,
            tracking_url=track_url,
        )
        if stage == "delivered" and not was_fulfilled and payment_mode in {"upi", "cash"} and order.total_amount > 0:
            _notify_user(
                vendor.user_id,
                role="vendor",
                category="payment",
                title=f"Payment received · Order #{order.id}",
                body=f"Recorded ₹{order.total_amount:.2f} via {payment_mode.upper()} for Order #{order.id}.",
                order_id=order.id,
                vendor_id=order.vendor_id,
                metadata={"amount": order.total_amount, "payment_mode": payment_mode},
                phone=vendor.phone,
                vendor_name=vendor_name,
                tracking_code=order.tracking_code,
                tracking_url=track_url,
            )

    return jsonify(_serialize_order_with_tracking(order, viewer_role="vendor"))


@app.get("/api/track/<string:tracking_code>")
def track_order_public(tracking_code):
    """Public live order tracking & delivery timeline endpoint shared via WhatsApp links."""
    clean_code = (tracking_code or "").strip().upper()
    if not clean_code:
        return jsonify({"error": "tracking_code_required"}), 400
    order = Order.query.filter(Order.tracking_code == clean_code).first()
    if order is None:
        return jsonify({"error": "tracking_not_found"}), 404

    vendor = db.session.get(Vendor, order.vendor_id)
    events = (
        OrderEvent.query.filter_by(order_id=order.id)
        .order_by(OrderEvent.created_at.asc(), OrderEvent.id.asc())
        .all()
    )
    if not events:
        events_data = [{
            "id": 0,
            "order_id": order.id,
            "stage": order.delivery_stage or "placed",
            "title": f"Order #{order.id} ({order.status})",
            "description": order.tracking_note or f"Mode: {order.mode}",
            "actor_role": "system",
            "created_at": order.created_at.isoformat() if order.created_at else None,
        }]
    else:
        events_data = [e.to_dict() for e in events]

    vendor_order_num = _vendor_order_number(order)
    return jsonify({
        "order_id": order.id,
        "vendor_order_number": vendor_order_num,
        "tracking_code": order.tracking_code,
        "tracking_url": _order_tracking_url(order),
        "mode": order.mode,
        "status": order.status,
        "delivery_stage": order.delivery_stage or ("delivered" if order.status == "fulfilled" else order.status or "placed"),
        "tracking_note": order.tracking_note,
        "tracking_updated_at": order.tracking_updated_at.isoformat() if order.tracking_updated_at else None,
        "created_at": order.created_at.isoformat() if order.created_at else None,
        "total_amount": order.total_amount,
        "items": [it.to_dict() for it in order.items],
        "vendor": {
            "id": vendor.id,
            "name": vendor.name,
            "category": vendor.category,
            "opening_hours": vendor.opening_hours,
            "upi_id": vendor.upi_id,
            "payment_qr_url": vendor.payment_qr_url,
        } if vendor else None,
        "events": events_data,
    })


@app.get("/track/<string:tracking_code>")
def track_order_web_page(tracking_code):
    """Browser-friendly live web tracking page when shared links point directly to this server."""
    clean_code = (tracking_code or "").strip().upper()
    public_base = os.environ.get("PUBLIC_APP_URL", "").strip().rstrip("/")
    req_host = (request.host_url or "").strip().rstrip("/")
    if public_base and public_base != req_host and "localhost" not in public_base:
        return redirect(f"{public_base}/track/{clean_code}", code=302)

    order = Order.query.filter(Order.tracking_code == clean_code).first() if clean_code else None
    if order is None:
        return (
            "<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>Order Not Found · Veggie Vendor</title></head>"
            "<body style='font-family:system-ui,sans-serif;background:#f5f7f3;padding:24px;text-align:center;color:#173c2c;'>"
            "<h2>Tracking code not found</h2><p>Please check your WhatsApp order link or ask the vendor for an update.</p></body></html>",
            404,
            {"Content-Type": "text/html; charset=utf-8"},
        )

    vendor = db.session.get(Vendor, order.vendor_id)
    v_num = _vendor_order_number(order)
    stage = order.delivery_stage or ("delivered" if order.status == "fulfilled" else order.status or "placed")
    steps = (
        [("placed", "Placed"), ("accepted", "Accepted"), ("packing", "Packing"), ("out_for_delivery", "On the way"), ("delivered", "Delivered")]
        if order.mode == "delivery"
        else [("placed", "Placed"), ("accepted", "Accepted"), ("packing", "Packing"), ("ready_for_pickup", "Ready Pickup"), ("delivered", "Delivered")]
    )
    step_keys = [s[0] for s in steps]
    curr_idx = step_keys.index(stage) if stage in step_keys else 0
    progress_pct = int(round((curr_idx / max(len(steps) - 1, 1)) * 100))

    nodes_html = "".join(
        f"<div style='flex:1;text-align:center;position:relative;z-index:2;'>"
        f"<div style='width:24px;height:24px;margin:0 auto 6px;border-radius:50%;display:grid;place-items:center;"
        f"font-size:12px;font-weight:700;background:{'#173c2c' if curr_idx >= i else '#fff'};"
        f"color:{'#fff' if curr_idx >= i else '#64736a'};border:2px solid {'#173c2c' if curr_idx >= i else '#cbd8cd'};'>"
        f"{'✓' if curr_idx >= i else i + 1}</div>"
        f"<div style='font-size:11px;font-weight:{'700' if curr_idx >= i else '500'};color:{'#173c2c' if curr_idx >= i else '#64736a'};'>{escape(lbl)}</div>"
        f"</div>"
        for i, (_k, lbl) in enumerate(steps)
    )
    items_html = "".join(
        f"<li style='display:flex;justify-content:space-between;padding:8px 0;border-bottom:1px dashed #e1e8e1;'>"
        f"<span><strong>{escape(it.product.name if it.product else 'Item')}</strong> ({it.quantity} {escape(it.product.unit if it.product else '')})</span>"
        f"<strong>₹{float(it.quantity) * float(it.unit_price):.2f}</strong></li>"
        for it in order.items
    )
    upi_html = ""
    if order.status != "cancelled" and vendor and vendor.upi_id:
        upi_href = (
            f"upi://pay?pa={escape(vendor.upi_id)}&pn={escape(vendor.name or 'Vendor')}"
            f"&am={float(order.total_amount or 0):.2f}&cu=INR&tn=Order%20%23{v_num}"
        )
        upi_html = (
            f"<div style='margin-top:14px;'><a href='{upi_href}' "
            f"style='display:inline-block;padding:10px 18px;border-radius:10px;background:#173c2c;color:#fff;text-decoration:none;font-weight:700;'>"
            f"Pay ₹{float(order.total_amount or 0):.2f} via UPI</a></div>"
        )
    note_html = (
        f"<div style='margin-top:12px;padding:10px 12px;border-radius:10px;background:#eef7f0;color:#173c2c;font-size:13px;'>{escape(order.tracking_note)}</div>"
        if order.tracking_note
        else ""
    )

    html_doc = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta http-equiv="refresh" content="15" />
  <title>Order #{v_num} Status · {escape(vendor.name if vendor else 'Veggie Vendor')}</title>
</head>
<body style="margin:0;font-family:system-ui,-apple-system,sans-serif;background:#f5f7f3;color:#1d2b24;padding:16px;">
  <div style="max-width:620px;margin:0 auto;background:#fff;border:1px solid #e1e8e1;border-radius:18px;padding:20px;box-shadow:0 12px 30px rgba(23,60,44,.06);">
    <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap;">
      <div>
        <div style="font-size:11px;font-weight:800;letter-spacing:.1em;text-transform:uppercase;color:#2d6a48;">Live Order Status</div>
        <h2 style="margin:4px 0 2px;color:#173c2c;">{escape(vendor.name if vendor else 'Veggie Vendor')}</h2>
        <div style="font-size:13px;color:#64736a;">Order #{v_num} · {escape(order.mode)} · Total ₹{float(order.total_amount or 0):.2f}</div>
      </div>
      <span style="padding:5px 11px;border-radius:999px;font-size:12px;font-weight:700;background:{'#fff0ed' if order.status == 'cancelled' else '#e9f4ec'};color:{'#a33b2c' if order.status == 'cancelled' else '#173c2c'};">
        {escape(stage.replace('_', ' ').title())}
      </span>
    </div>
    {"" if order.status == "cancelled" else f"<div style='position:relative;display:flex;align-items:flex-start;margin:20px 0 12px;'><div style='position:absolute;top:12px;left:10%;right:10%;height:3px;background:#dfe7e1;z-index:1;border-radius:999px;'><div style='height:100%;width:{progress_pct}%;background:#173c2c;border-radius:999px;'></div></div>{nodes_html}</div>"}
    {note_html}
    {upi_html}
    <h4 style="margin:18px 0 6px;color:#173c2c;">Items Ordered</h4>
    <ul style="list-style:none;margin:0;padding:0;font-size:14px;">{items_html}</ul>
    <div style="margin-top:14px;font-size:11.5px;color:#64736a;">Tracking Code: <strong>{escape(order.tracking_code)}</strong> · Auto-refreshes every 15s</div>
  </div>
</body>
</html>"""
    return Response(html_doc, status=200, mimetype="text/html")


@app.get("/api/vendors/<int:vendor_id>/procurement-list")
@require_auth
@require_role("vendor")
def get_procurement_list(vendor_id):
    """The AI-adjusted consolidated shopping list: pre-orders + predicted
    walk-in demand, combined per product. This is what the vendor takes
    to the wholesale market.
    ---
    tags:
      - Demand
    parameters:
      - name: vendor_id
        in: path
        type: integer
        required: true
      - name: date
        in: query
        type: string
        required: false
        description: Target date, defaults to today. Format YYYY-MM-DD.
    responses:
      200:
        description: Consolidated procurement list
    """
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403
    try:
        target_date = parse_date(request.args.get("date"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    procurement_list = build_procurement_list(vendor_id, target_date)
    return jsonify(
        {"date": target_date.isoformat(), "procurement_list": procurement_list}
    )


@app.patch("/api/demand/<int:request_id>/confirm")
@require_auth
@require_role("vendor")
def confirm_demand_request(request_id):
    """Mark a buyer's request as confirmed, optionally recording a
    token UPI payment that locks in the order.
    ---
    tags:
      - Demand
    parameters:
      - name: request_id
        in: path
        type: integer
        required: true
      - name: body
        in: body
        required: false
        schema:
          type: object
          properties:
            token_paid: {type: boolean}
    responses:
      200:
        description: Updated demand request
      404:
        description: Request not found
    """
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400

    req_entry = db.session.get(DemandRequest, request_id)
    if req_entry is None:
        return jsonify({"error": "demand_request_not_found"}), 404
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != req_entry.vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own orders"}), 403

    req_entry.status = "confirmed"
    if data.get("token_paid"):
        req_entry.payment_status = "token_paid"
    db.session.commit()
    vendor_obj = g.current_user.vendor_profile
    vendor_name = vendor_obj.name if vendor_obj else "Vendor"
    prod_name = req_entry.product.name if req_entry.product else "produce"
    token_note = " Token UPI payment marked paid." if data.get("token_paid") else ""
    if req_entry.buyer and req_entry.buyer.user_id:
        _notify_user(
            req_entry.buyer.user_id,
            role="customer",
            category="preorder_confirmed",
            title=f"Pre-order #{req_entry.id} confirmed",
            body=f"{vendor_name} confirmed {prod_name} ({req_entry.quantity}) for {req_entry.requested_for_date.isoformat()}.{token_note}",
            vendor_id=req_entry.vendor_id,
            metadata={
                "demand_id": req_entry.id,
                "token_paid": bool(data.get("token_paid")),
                "requested_for_date": req_entry.requested_for_date.isoformat(),
            },
            phone=req_entry.buyer.phone,
            vendor_name=vendor_name,
        )
    if vendor_obj and vendor_obj.user_id:
        _notify_user(
            vendor_obj.user_id,
            role="vendor",
            category="preorder_confirmed",
            title=f"Pre-order #{req_entry.id} confirmed",
            body=f"Confirmed {prod_name} ({req_entry.quantity}) for {req_entry.buyer.name if req_entry.buyer else 'Customer'} ({req_entry.requested_for_date.isoformat()}).{token_note}",
            vendor_id=req_entry.vendor_id,
            metadata={
                "demand_id": req_entry.id,
                "token_paid": bool(data.get("token_paid")),
                "requested_for_date": req_entry.requested_for_date.isoformat(),
            },
            phone=vendor_obj.phone,
            vendor_name=vendor_name,
        )
    return jsonify(req_entry.to_dict())


# ---------- Transactions ----------

@app.get("/api/vendors/<int:vendor_id>/transactions")
@require_auth
@require_role("vendor")
def list_vendor_transactions(vendor_id):
    """List recorded payment transactions for a vendor (supports optional ?page=&per_page=)."""
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403
    query = Transaction.query.filter_by(vendor_id=vendor_id).order_by(Transaction.timestamp.desc())
    result, err = paginate_query(query)
    if err:
        return err
    return jsonify(result)


@app.post("/api/transactions")
@require_auth
@require_role("vendor")
def record_transaction():
    """Record a payment transaction (UPI or cash).
    ---
    tags:
      - Transactions
    parameters:
      - name: body
        in: body
        required: true
        schema:
          type: object
          required: [vendor_id, amount]
          properties:
            vendor_id: {type: integer}
            buyer_id: {type: integer}
            amount: {type: number}
            mode: {type: string, enum: [upi, cash], default: upi}
    responses:
      201:
        description: Transaction recorded
    """
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400

    if "vendor_id" not in data or "amount" not in data:
        return jsonify({"error": "vendor_id and amount are required"}), 400
    try:
        vendor_id = parse_int(data["vendor_id"], "vendor_id")
        amount = parse_positive_number(data["amount"], "amount")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403

    buyer_id = data.get("buyer_id")
    if buyer_id is not None and buyer_id != "":
        try:
            buyer_id = parse_int(buyer_id, "buyer_id")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        if not db.session.get(Buyer, buyer_id):
            return jsonify({"error": "buyer_not_found"}), 400
    else:
        buyer_id = None

    mode = data.get("mode", "upi")
    if mode not in {"upi", "cash"}:
        return jsonify({"error": "invalid_mode"}), 400

    txn = Transaction(
        vendor_id=vendor_id,
        buyer_id=buyer_id,
        amount=amount,
        mode=mode,
    )
    db.session.add(txn)
    db.session.commit()
    vendor = db.session.get(Vendor, vendor_id)
    buyer = db.session.get(Buyer, buyer_id) if buyer_id else None
    _notify_user(
        g.current_user.id,
        role="vendor",
        category="payment",
        title="Payment logged",
        body=f"Recorded {mode.upper()} payment of ₹{amount:.2f}" + (f" from {buyer.name}." if buyer else "."),
        vendor_id=vendor_id,
        metadata={"transaction_id": txn.id, "amount": amount, "payment_mode": mode},
        phone=vendor.phone if vendor else None,
    )
    if buyer and buyer.user_id:
        _notify_user(
            buyer.user_id,
            role="customer",
            category="payment",
            title="Payment receipt",
            body=f"{vendor.name if vendor else 'Vendor'} confirmed your {mode.upper()} payment of ₹{amount:.2f}.",
            vendor_id=vendor_id,
            metadata={"transaction_id": txn.id, "amount": amount, "payment_mode": mode},
            phone=buyer.phone,
        )
    return jsonify(txn.to_dict()), 201


# ---------- Produce Photos ----------


@app.get("/api/vendors/<int:vendor_id>/photos")
def list_vendor_photos(vendor_id):
    """List persistent produce photos for a vendor."""
    if not db.session.get(Vendor, vendor_id):
        return jsonify({"error": "vendor_not_found"}), 404
    photos = (
        VendorPhoto.query.filter_by(vendor_id=vendor_id)
        .order_by(VendorPhoto.created_at.desc(), VendorPhoto.id.desc())
        .all()
    )
    return jsonify([p.to_dict() for p in photos])


@app.post("/api/vendors/<int:vendor_id>/photos")
@require_auth
@require_role("vendor")
def add_vendor_photo(vendor_id):
    """Upload a produce photo (multipart file) or register an HTTP/HTTPS image URL."""
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403

    if "file" in request.files:
        saved, err = _save_uploaded_image_file(request.files["file"], f"vendor_{vendor_id}")
        if err:
            return err
        url, local_name = saved

        caption = (request.form.get("caption") or "").strip()[:200] or None
        photo = VendorPhoto(
            vendor_id=vendor_id,
            caption=caption,
            url=url,
            filename=local_name,
        )
        db.session.add(photo)
        db.session.commit()
        return jsonify(photo.to_dict()), 201

    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body or multipart file is required"}), 400
    url = str(data.get("url") or "").strip()
    if not (url.startswith("http://") or url.startswith("https://")):
        return jsonify({"error": "invalid_image_url", "message": "Provide an HTTP or HTTPS image URL"}), 400
    caption = str(data.get("caption") or "").strip()[:200] or None
    photo = VendorPhoto(vendor_id=vendor_id, caption=caption, url=url[:500])
    db.session.add(photo)
    db.session.commit()
    return jsonify(photo.to_dict()), 201


@app.post("/api/vendors/<int:vendor_id>/payment-qr")
@require_auth
@require_role("vendor")
def upload_vendor_payment_qr(vendor_id):
    """Upload a vendor's UPI Payment QR image file or set an HTTP/HTTPS QR image URL."""
    vendor = db.session.get(Vendor, vendor_id)
    if vendor is None:
        return jsonify({"error": "vendor_not_found"}), 404
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403

    if "file" in request.files:
        saved, err = _save_uploaded_image_file(request.files["file"], f"vendor_{vendor_id}_payqr")
        if err:
            return err
        url, _local_name = saved
    else:
        data = request.get_json(silent=True) or {}
        if not isinstance(data, dict):
            return jsonify({"error": "JSON body or multipart file is required"}), 400
        url = str(data.get("url") or "").strip()
        if not (url.startswith("http://") or url.startswith("https://")):
            return jsonify({"error": "invalid_image_url", "message": "Provide an HTTP or HTTPS image URL"}), 400
        url = url[:500]

    vendor.payment_qr_url = url
    db.session.commit()
    if mongo_store.is_enabled():
        updated_doc = mongo_store.update_vendor(vendor_id, {"payment_qr_url": url})
        if updated_doc is not None:
            return jsonify(mongo_store.vendor_doc_to_dict(updated_doc)), 201
    return jsonify(vendor.to_dict()), 201


@app.delete("/api/vendors/<int:vendor_id>/payment-qr")
@require_auth
@require_role("vendor")
def delete_vendor_payment_qr(vendor_id):
    """Remove a vendor's saved payment QR image."""
    vendor = db.session.get(Vendor, vendor_id)
    if vendor is None:
        return jsonify({"error": "vendor_not_found"}), 404
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403
    vendor.payment_qr_url = None
    db.session.commit()
    if mongo_store.is_enabled():
        updated_doc = mongo_store.update_vendor(vendor_id, {"payment_qr_url": None})
        if updated_doc is not None:
            return jsonify(mongo_store.vendor_doc_to_dict(updated_doc))
    return jsonify(vendor.to_dict())


@app.delete("/api/vendors/<int:vendor_id>/photos/<int:photo_id>")
@require_auth
@require_role("vendor")
def delete_vendor_photo(vendor_id, photo_id):
    """Delete a saved produce photo."""
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403
    photo = db.session.get(VendorPhoto, photo_id)
    if photo is None or photo.vendor_id != vendor_id:
        return jsonify({"error": "photo_not_found"}), 404
    delete_photo_file(photo.filename, app.config["UPLOAD_FOLDER"], photo.url)
    db.session.delete(photo)
    db.session.commit()
    return jsonify({"deleted": photo_id})


@app.get("/api/uploads/cloud/<path:key>")
def serve_cloud_photo(key):
    """Serve a produce image from Cloudflare R2 / S3 when no public bucket URL is configured."""
    result = get_photo_bytes(key)
    if result is None:
        return jsonify({"error": "photo_not_found"}), 404
    data, content_type = result
    return Response(
        data,
        mimetype=content_type,
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )


@app.get("/api/uploads/<path:filename>")
def serve_uploaded_photo(filename):
    """Serve an uploaded produce image."""
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename)


@app.post("/api/vendors/<int:vendor_id>/assistant")
@require_auth
@require_role("vendor")
def vendor_assistant(vendor_id):
    """Answer natural-language vendor business questions via the LangGraph StateGraph copilot."""
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400
    question = str(data.get("question") or "").strip()
    if not question:
        return jsonify({"error": "question is required"}), 400
    ref_date = vendor_local_date(g.current_user.vendor_profile)
    result = run_copilot(vendor_id, question, ref_date=ref_date, thread_id=data.get("thread_id"))
    return jsonify(result)


@app.post("/api/vendors/<int:vendor_id>/assistant/stream")
@require_auth
@require_role("vendor")
def vendor_assistant_stream(vendor_id):
    """Stream LangGraph StateGraph steps, trace spans, and final answer/interrupt via SSE."""
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400
    question = str(data.get("question") or "").strip()
    if not question:
        return jsonify({"error": "question is required"}), 400
    ref_date = vendor_local_date(g.current_user.vendor_profile)
    thread_id = data.get("thread_id")

    @stream_with_context
    def generate():
        yield f"event: step\ndata: {json.dumps({'stage': 'guard_and_route', 'message': 'Checking guardrails & routing intent...'})}\n\n"
        result = run_copilot(vendor_id, question, ref_date=ref_date, thread_id=thread_id)
        for span in result.get("trace_spans", []):
            yield f"event: trace\ndata: {json.dumps(span)}\n\n"
        event_name = "interrupt" if result.get("status") == "interrupted" else "answer"
        yield f"event: {event_name}\ndata: {json.dumps(result)}\n\n"
        yield "event: done\ndata: {}\n\n"

    return Response(generate(), mimetype="text/event-stream")


@app.post("/api/vendors/<int:vendor_id>/assistant/resume")
@require_auth
@require_role("vendor")
def vendor_assistant_resume(vendor_id):
    """Resume an interrupted LangGraph HITL checkpoint with vendor approval decision."""
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict) or not data.get("thread_id"):
        return jsonify({"error": "thread_id is required"}), 400
    try:
        result = resume_copilot(
            str(data["thread_id"]),
            {"approved": bool(data.get("approved")), "token_paid": bool(data.get("token_paid"))},
            expected_vendor_id=vendor_id,
        )
    except PermissionError:
        return jsonify({"error": "forbidden", "message": "thread does not belong to this vendor"}), 403
    return jsonify(result)


@app.get("/api/vendors/<int:vendor_id>/anomalies")
@require_auth
@require_role("vendor")
def vendor_anomalies(vendor_id):
    """Return statistical sales/wastage anomalies and forecast backtest metrics."""
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403
    ref_date = vendor_local_date(g.current_user.vendor_profile)
    return jsonify({
        "anomalies": detect_vendor_anomalies(vendor_id, ref_date=ref_date),
        "backtest": backtest_forecaster(vendor_id),
    })


@app.get("/api/vendors/<int:vendor_id>/eval")
@require_auth
@require_role("vendor")
def vendor_evaluation(vendor_id):
    """Run the golden evaluation harness for NLP, Hybrid RAG, Text-to-SQL, and PII masking."""
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403
    return jsonify(run_evaluation_suite(vendor_id=vendor_id))


@app.post("/api/match-products")
def match_products():
    """Match free-form buyer text against the product catalog using
    difflib character similarity and token overlap.
    Handles messy input like 'thakkali 2kg, ulli konjam' without the
    buyer needing to pick exact names from a dropdown.
    ---
    tags:
      - Demand
    parameters:
      - name: body
        in: body
        required: true
        schema:
          type: object
          required: [text]
          properties:
            text:
              type: string
              example: "thakkali 2kg, konjam ulli, coriander"
    responses:
      200:
        description: Parsed items with matched product and confidence score
    """
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400

    text = data.get("text", "")
    if not text.strip():
        return jsonify({"error": "text is required"}), 400

    products = [p.to_dict() for p in Product.query.all()]
    if not products:
        return jsonify({"error": "no products in catalog yet"}), 400

    matcher = ProductMatcher(products)
    matched = matcher.parse_list(text)
    return jsonify({"input_text": text, "matches": matched})


@app.post("/api/notifications/register")
@require_auth
def register_push_token():
    """Register or refresh an FCM device push token for the signed-in user."""
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400
    token = str(data.get("token") or "").strip()
    if not token:
        return jsonify({"error": "token is required"}), 400
    if len(token) > 512:
        return jsonify({"error": "invalid_token_length"}), 400

    platform = str(data.get("platform") or "android").strip().lower()[:20] or "android"
    device_name = str(data.get("device_name") or "").strip()[:120] or None

    existing = DeviceToken.query.filter_by(token=token).first()
    if existing:
        existing.user_id = g.current_user.id
        existing.role = g.current_user.role
        existing.platform = platform
        existing.device_name = device_name or existing.device_name
        existing.updated_at = datetime.now(timezone.utc)
        row = existing
    else:
        row = DeviceToken(
            user_id=g.current_user.id,
            role=g.current_user.role,
            token=token,
            platform=platform,
            device_name=device_name,
        )
        db.session.add(row)
    db.session.commit()
    return jsonify({"registered": True, "device": row.to_dict(), "fcm_configured": is_fcm_configured()}), 201


@app.delete("/api/notifications/register")
@require_auth
def unregister_push_token():
    """Remove an FCM device token on logout."""
    data = request.get_json(silent=True) or {}
    token = str(data.get("token") or "").strip() if isinstance(data, dict) else ""
    q = DeviceToken.query.filter_by(user_id=g.current_user.id)
    if token:
        q = q.filter_by(token=token)
    removed = q.delete(synchronize_session=False)
    db.session.commit()
    return jsonify({"removed": removed})


@app.get("/api/notifications/status")
@require_auth
def push_notification_status():
    """Return FCM push notification & Cloudflare R2 storage status for the signed-in user."""
    count = DeviceToken.query.filter_by(user_id=g.current_user.id).count()
    unread = NotificationMessage.query.filter_by(user_id=g.current_user.id, is_read=False).count()
    return jsonify({
        "fcm_configured": is_fcm_configured(),
        "registered_devices": count,
        "unread_messages": unread,
        "channels": get_messaging_channels_status(),
        "storage": get_storage_status(),
        "vision_enabled": is_vision_enabled(),
    })


@app.post("/api/notifications/test")
@require_auth
def send_test_push_notification():
    """Trigger a diagnostic FCM push to the signed-in user's registered device(s)."""
    fcm_ready = is_fcm_configured()
    tokens = [
        r.token
        for r in DeviceToken.query.filter_by(user_id=g.current_user.id).all()
        if r.token
    ]
    if not tokens:
        return jsonify({
            "ok": False,
            "fcm_configured": fcm_ready,
            "registered_devices": 0,
            "sent": 0,
            "failed": 0,
            "skipped": "no_tokens",
            "message": "No Android device push token is registered for this account yet. Open the Android APK and allow notifications.",
        })
    if not fcm_ready:
        return jsonify({
            "ok": False,
            "fcm_configured": False,
            "registered_devices": len(tokens),
            "sent": 0,
            "failed": 0,
            "skipped": "not_configured",
            "message": "Server push key is missing. Set FIREBASE_SERVICE_ACCOUNT_JSON on Render to send notifications outside the app.",
        })
    res = send_push_to_tokens(
        tokens,
        "Veggie Vendor · Test Alert",
        "Push notifications are active and working outside the app!",
        data={"type": "test_push", "user_id": str(g.current_user.id)},
    )
    stale = res.get("unregistered_tokens") or []
    if stale:
        DeviceToken.query.filter(DeviceToken.token.in_(stale)).delete(synchronize_session=False)
        db.session.commit()
    sent = int(res.get("sent") or 0)
    failed = int(res.get("failed") or 0)
    return jsonify({
        "ok": sent > 0,
        "fcm_configured": True,
        "registered_devices": max(0, len(tokens) - len(stale)),
        "sent": sent,
        "failed": failed,
        "skipped": res.get("skipped"),
        "message": (
            f"Sent test push to {sent} device(s)."
            if sent > 0
            else "Push delivery failed. Re-open the app or check Firebase credentials."
        ),
    })


@app.get("/api/messages")
@require_auth
def list_my_messages():
    """List persistent booking, order status, payment, and pre-order messages for the signed-in user."""
    unread_only = str(request.args.get("unread_only", "")).strip().lower() in {"1", "true", "yes"}
    try:
        limit = min(max(int(request.args.get("limit", 40)), 1), 100)
    except ValueError:
        limit = 40
    q = NotificationMessage.query.filter_by(user_id=g.current_user.id)
    if unread_only:
        q = q.filter_by(is_read=False)
    rows = q.order_by(NotificationMessage.created_at.desc(), NotificationMessage.id.desc()).limit(limit).all()
    unread_count = NotificationMessage.query.filter_by(user_id=g.current_user.id, is_read=False).count()
    return jsonify({
        "messages": [r.to_dict() for r in rows],
        "unread_count": unread_count,
        "channels": get_messaging_channels_status(),
    })


@app.patch("/api/messages/<int:msg_id>/read")
@require_auth
def mark_message_read(msg_id):
    """Mark one notification message as read."""
    row = db.session.get(NotificationMessage, msg_id)
    if row is None:
        return jsonify({"error": "message_not_found"}), 404
    if row.user_id != g.current_user.id:
        return jsonify({"error": "forbidden"}), 403
    row.is_read = True
    db.session.commit()
    return jsonify(row.to_dict())


@app.post("/api/messages/read-all")
@require_auth
def mark_all_messages_read():
    """Mark all notification messages for the signed-in user as read."""
    updated = (
        NotificationMessage.query.filter_by(user_id=g.current_user.id, is_read=False)
        .update({"is_read": True}, synchronize_session=False)
    )
    db.session.commit()
    return jsonify({"marked_read": updated})


@app.post("/api/messages/send")
@require_auth
def send_direct_order_message():
    """Send a quick direct message linked to an order between buyer and vendor."""
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400
    text = str(data.get("message") or "").strip()
    if not text:
        return jsonify({"error": "message is required"}), 400
    if len(text) > 500:
        return jsonify({"error": "message_too_long"}), 400
    if "order_id" not in data:
        return jsonify({"error": "order_id is required"}), 400
    try:
        order_id = parse_int(data["order_id"], "order_id")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    order = db.session.get(Order, order_id)
    if order is None:
        return jsonify({"error": "order_not_found"}), 404

    user = g.current_user
    vendor = db.session.get(Vendor, order.vendor_id)
    vendor_name = vendor.name if vendor else None
    track_url = _order_tracking_url(order)
    buyer = order.buyer
    if user.role == "customer":
        if not buyer or buyer.user_id != user.id:
            return jsonify({"error": "forbidden"}), 403
        if not vendor or not vendor.user_id:
            return jsonify({"error": "recipient_unavailable"}), 400
        _record_order_event(order.id, "message", f"Customer message · {user.name}", text, actor_role="customer")
        res = _notify_user(
            vendor.user_id,
            role="vendor",
            category="direct_message",
            title=f"Message from {user.name} · Order #{order.id}",
            body=text,
            order_id=order.id,
            vendor_id=order.vendor_id,
            metadata={"sender_role": "customer", "sender_name": user.name},
            phone=vendor.phone,
            vendor_name=vendor_name,
            tracking_code=order.tracking_code,
            tracking_url=track_url,
        )
    elif user.role == "vendor":
        if not user.vendor_profile or user.vendor_profile.id != order.vendor_id:
            return jsonify({"error": "forbidden"}), 403
        if not buyer or not buyer.user_id:
            return jsonify({"error": "recipient_unavailable"}), 400
        _record_order_event(order.id, "message", f"Vendor update · {vendor_name or user.name}", text, actor_role="vendor")
        res = _notify_user(
            buyer.user_id,
            role="customer",
            category="direct_message",
            title=f"Message from {vendor_name or user.name} · Order #{order.id}",
            body=text,
            order_id=order.id,
            vendor_id=order.vendor_id,
            metadata={"sender_role": "vendor", "sender_name": vendor_name or user.name},
            phone=buyer.phone,
            vendor_name=vendor_name,
            tracking_code=order.tracking_code,
            tracking_url=track_url,
        )
    else:
        return jsonify({"error": "forbidden"}), 403

    return jsonify(res or {"sent": False}), 201


@app.get("/api/storage/status")
@require_auth
def storage_status():
    """Return active photo storage provider details (Cloudflare R2, S3, or local disk)."""
    return jsonify(get_storage_status())


@app.get("/api/webhooks/whatsapp")
def verify_whatsapp_webhook():
    """Meta WhatsApp Cloud API webhook verification challenge."""
    expected_token = os.environ.get("WHATSAPP_VERIFY_TOKEN", "").strip()
    mode = request.args.get("hub.mode")
    token = request.args.get("hub.verify_token")
    challenge = request.args.get("hub.challenge", "")
    if mode == "subscribe" and expected_token and secrets.compare_digest(token or "", expected_token):
        return Response(challenge, status=200, mimetype="text/plain")
    return jsonify({"error": "webhook_verification_failed"}), 403


@app.post("/api/webhooks/whatsapp")
def receive_whatsapp_webhook():
    """Receive incoming WhatsApp messages, activate free 24h replies, and forward order notes."""
    raw_body = request.get_data()
    sig_header = request.headers.get("X-Hub-Signature-256", "")
    if not verify_whatsapp_webhook_signature(raw_body, sig_header):
        return jsonify({"error": "invalid_signature"}), 403

    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"status": "ok", "processed": 0})

    processed = 0
    brand = get_brand_name()
    greetings = {"hi", "hello", "hey", "start", "activate", "ok", "yes", "vanakkam", "namaste"}

    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            for msg in value.get("messages") or []:
                from_digits = "".join(ch for ch in str(msg.get("from") or "") if ch.isdigit())
                if not from_digits:
                    continue
                msg_text = (
                    (msg.get("text") or {}).get("body")
                    or (msg.get("button") or {}).get("text")
                    or ""
                ).strip()
                last10 = from_digits[-10:] if len(from_digits) >= 10 else from_digits
                phone_match = db.or_(
                    User.phone == from_digits,
                    User.phone == f"+{from_digits}",
                    User.phone.endswith(last10),
                )
                matched_user = (
                    User.query.filter(User.role == "customer", phone_match).first()
                    or User.query.filter(phone_match).first()
                )
                processed += 1

                reply_lines = [
                    f"*{brand}*",
                    "WhatsApp order & delivery alerts are active for the next 24 hours.",
                ]
                latest_order = None
                if matched_user and matched_user.buyer_profile is not None:
                    latest_order = (
                        Order.query.filter_by(buyer_id=matched_user.buyer_profile.id)
                        .order_by(Order.created_at.desc(), Order.id.desc())
                        .first()
                    )
                if latest_order is not None:
                    stage_label = (latest_order.delivery_stage or latest_order.status or "placed").replace("_", " ").title()
                    track_url = _order_tracking_url(latest_order)
                    reply_lines.append(f"Latest Order #{latest_order.id}: {stage_label} ({latest_order.mode}).")
                    if track_url:
                        reply_lines.append(f"Track live: {track_url}")

                    clean_words = {w.strip(".,!?") for w in msg_text.lower().split()}
                    if msg_text and not (clean_words <= greetings):
                        vendor = db.session.get(Vendor, latest_order.vendor_id)
                        _record_order_event(
                            latest_order.id,
                            "message",
                            f"WhatsApp reply · {matched_user.name}",
                            msg_text,
                            actor_role="customer",
                        )
                        if vendor and vendor.user_id:
                            _notify_user(
                                vendor.user_id,
                                role="vendor",
                                category="direct_message",
                                title=f"WhatsApp reply from {matched_user.name} · Order #{latest_order.id}",
                                body=msg_text,
                                order_id=latest_order.id,
                                vendor_id=latest_order.vendor_id,
                                metadata={"sender_role": "customer", "via": "whatsapp"},
                                phone=vendor.phone,
                                vendor_name=vendor.name,
                                tracking_code=latest_order.tracking_code,
                                tracking_url=track_url,
                            )

                try:
                    send_whatsapp_text_reply(from_digits, "\n".join(reply_lines))
                except Exception as exc:
                    app.logger.debug("WhatsApp webhook auto-reply skipped: %s", exc)

    return jsonify({"status": "ok", "processed": processed})


def _forward_support_to_owners(ticket: SupportFeedback) -> list[str]:
    """Forward feedback to configured owner notification channels cleanly without failing requests."""
    delivered: list[str] = ["saved_db"]
    summary_text = (
        f"[Support #{ticket.id}] ({ticket.role}) {ticket.user_name or 'User'} "
        f"[{ticket.category}]"
        + (f" ★{ticket.rating}/5" if ticket.rating else "")
        + (f" · {ticket.subject}" if ticket.subject else "")
        + f": {ticket.message}"
    )
    app.logger.info("SUPPORT_FEEDBACK %s", summary_text)

    webhook_url = os.environ.get("SUPPORT_WEBHOOK_URL", "").strip()
    if webhook_url:
        try:
            import httpx
            resp = httpx.post(
                webhook_url,
                json={"text": summary_text, "feedback": ticket.to_dict()},
                timeout=4.0,
            )
            if 200 <= resp.status_code < 300:
                delivered.append("webhook")
        except Exception as exc:
            app.logger.warning("Support webhook delivery failed: %s", exc)

    owner_phone = os.environ.get("SUPPORT_WHATSAPP_PHONE", "").strip() or os.environ.get("OWNER_WHATSAPP_PHONE", "").strip()
    if owner_phone:
        try:
            if send_whatsapp_text_reply(owner_phone, summary_text[:950]):
                delivered.append("whatsapp")
        except Exception as exc:
            app.logger.warning("Support WhatsApp owner forward skipped: %s", exc)

    return delivered


def _support_contact_links() -> dict:
    support_email = os.environ.get("SUPPORT_EMAIL", "").strip()
    wa_url = get_whatsapp_activate_url("Hi Veggie Vendor Support team! I have feedback/support request:")
    return {
        "support_email": support_email or None,
        "whatsapp_support_url": wa_url,
    }


@app.post("/api/support/feedback")
@require_auth
def submit_support_feedback():
    """Submit app performance feedback, suggestions, or support questions from vendor or customer."""
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400

    message = str(data.get("message") or "").strip()
    if not message:
        return jsonify({"error": "Please enter your feedback or support message."}), 400
    if len(message) > 4000:
        return jsonify({"error": "Message must be 4000 characters or fewer."}), 400

    allowed_categories = {"performance", "suggestion", "bug", "support", "general"}
    category = str(data.get("category") or "general").strip().lower()
    if category not in allowed_categories:
        category = "general"

    raw_rating = data.get("rating")
    rating = None
    if raw_rating is not None and raw_rating != "":
        try:
            rating = int(raw_rating)
            if not (1 <= rating <= 5):
                return jsonify({"error": "rating must be between 1 and 5"}), 400
        except (TypeError, ValueError):
            return jsonify({"error": "rating must be an integer between 1 and 5"}), 400

    subject = str(data.get("subject") or "").strip()[:160] or None
    page_context = str(data.get("page_context") or "").strip()[:120] or None
    user = g.current_user

    ticket = SupportFeedback(
        user_id=user.id,
        user_name=(user.name or "")[:120],
        user_phone=(user.phone or "")[:30],
        role=(user.role or "customer")[:20],
        category=category,
        rating=rating,
        subject=subject,
        message=message,
        page_context=page_context,
        status="received",
    )
    db.session.add(ticket)
    db.session.commit()

    delivered = _forward_support_to_owners(ticket)
    try:
        _notify_user(
            user.id,
            role=user.role,
            category="direct_message",
            title=f"Support & Feedback #{ticket.id} received",
            body="Thank you! Your message has reached the Veggie Vendor team.",
            metadata={"ticket_id": ticket.id, "support_category": ticket.category},
        )
    except Exception:
        pass

    return jsonify({
        "ticket": ticket.to_dict(),
        "delivered": delivered,
        **_support_contact_links(),
    }), 201


@app.get("/api/support/feedback")
@require_auth
def list_my_support_feedback():
    """Return support & feedback tickets submitted by the authenticated user."""
    rows = (
        SupportFeedback.query.filter_by(user_id=g.current_user.id)
        .order_by(SupportFeedback.created_at.desc(), SupportFeedback.id.desc())
        .limit(25)
        .all()
    )
    return jsonify({
        "items": [r.to_dict() for r in rows],
        **_support_contact_links(),
    })


@app.get("/api/vendors/<int:vendor_id>/credits")
@require_auth
@require_role("vendor")
def list_vendor_credits(vendor_id):
    """List a vendor's customer credit ledger ('udhaar') entries."""
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403
    rows = (
        CreditEntry.query.filter_by(vendor_id=vendor_id)
        .order_by(CreditEntry.status.asc(), CreditEntry.created_at.desc(), CreditEntry.id.desc())
        .all()
    )
    unpaid_total = round(sum(float(r.amount or 0) for r in rows if r.status == "unpaid"), 2)
    return jsonify({
        "unpaid_total": unpaid_total,
        "entries": [r.to_dict() for r in rows],
    })


@app.post("/api/vendors/<int:vendor_id>/credits")
@require_auth
@require_role("vendor")
def create_vendor_credit(vendor_id):
    """Add an unpaid credit ledger ('udhaar') entry for a customer."""
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400
    customer_name = str(data.get("customer_name") or "").strip()
    if len(customer_name) < 2:
        return jsonify({"error": "customer_name is required"}), 400
    try:
        amount = parse_non_negative_number(data.get("amount"), "amount")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if amount <= 0:
        return jsonify({"error": "amount must be greater than 0"}), 400
    customer_phone = str(data.get("customer_phone") or "").strip()[:30] or None
    note = str(data.get("note") or "").strip()[:240] or None
    entry = CreditEntry(
        vendor_id=vendor_id,
        customer_name=customer_name[:120],
        customer_phone=customer_phone,
        amount=amount,
        note=note,
        status="unpaid",
    )
    db.session.add(entry)
    db.session.commit()
    return jsonify(entry.to_dict()), 201


@app.post("/api/vendors/<int:vendor_id>/credits/<int:credit_id>/pay")
@require_auth
@require_role("vendor")
def mark_vendor_credit_paid(vendor_id, credit_id):
    """Settle an unpaid credit entry and record the collected payment transaction."""
    if g.current_user.vendor_profile is None or g.current_user.vendor_profile.id != vendor_id:
        return jsonify({"error": "forbidden", "message": "vendor access only for your own profile"}), 403
    entry = CreditEntry.query.filter_by(id=credit_id, vendor_id=vendor_id).first()
    if not entry:
        return jsonify({"error": "credit_entry_not_found"}), 404
    if entry.status == "paid":
        return jsonify(entry.to_dict())

    data = request.get_json(silent=True) or {}
    mode = str((data.get("mode") if isinstance(data, dict) else None) or "cash").strip().lower()
    if mode not in {"cash", "upi"}:
        mode = "cash"
    entry.status = "paid"
    entry.paid_mode = mode
    entry.paid_at = datetime.now(timezone.utc)
    db.session.add(Transaction(vendor_id=vendor_id, amount=entry.amount, mode=mode))
    db.session.commit()
    return jsonify(entry.to_dict())


@app.get("/data-deletion")
@app.get("/api/data-deletion")
def data_deletion_instructions():
    """Public Data Deletion Instructions page for Meta App Review and Play Store compliance."""
    html = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Veggie Vendor — Data Deletion Instructions</title>
  <style>
    body { font-family: system-ui, -apple-system, sans-serif; margin: 0; padding: 24px; background: #f5f7f3; color: #1d2b24; line-height: 1.6; }
    main { max-width: 720px; margin: 0 auto; background: #fff; padding: 28px; border-radius: 16px; border: 1px solid #e1e8e1; }
    h1 { color: #173c2c; margin-top: 0; font-size: 24px; }
    h2 { color: #205239; font-size: 17px; margin-top: 22px; }
    ol { padding-left: 20px; }
    li { margin-bottom: 10px; }
    a { color: #2d6a48; }
  </style>
</head>
<body>
  <main>
    <h1>Veggie Vendor — User Data Deletion Instructions</h1>
    <p>You can permanently delete your Veggie Vendor account and all associated personal data (profile, phone number, orders, stock entries, uploaded photos, and notification tokens) at any time.</p>
    <h2>How to Request Account &amp; Data Deletion</h2>
    <ol>
      <li><strong>In-App Request:</strong> Sign in to the Veggie Vendor web or Android app, open <em>Support &amp; Feedback</em>, select <strong>Account Support</strong>, and submit a request stating <em>"Delete my account and data"</em> with your registered phone number and role (Customer or Vendor).</li>
      <li><strong>WhatsApp / Direct Support:</strong> If you interacted via WhatsApp Cloud notifications or cannot sign in, reply requesting <em>account deletion</em> along with your registered phone number.</li>
      <li><strong>Deletion Scope &amp; Timeline:</strong> Verified requests delete your user account, vendor/customer profile, active device tokens, notification inbox, and stored uploads across SQL/MongoDB databases within <strong>7 days</strong>.</li>
    </ol>
    <p><a href="/privacy-policy">Read Privacy Policy</a></p>
  </main>
</body>
</html>"""
    confirmation_code = str(request.args.get("confirmation") or "").strip()[:64]
    confirmation_banner = (
        f"<div class='confirm-box'><strong>Request Recorded:</strong> Confirmation code "
        f"<code>{escape(confirmation_code)}</code>. Associated data is queued for deletion within 7 days.</div>"
        if confirmation_code
        else ""
    )
    html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Veggie Vendor — Data Deletion Instructions</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; margin: 0; padding: 24px; background: #f5f7f3; color: #1d2b24; line-height: 1.6; }}
    main {{ max-width: 720px; margin: 0 auto; background: #fff; padding: 28px; border-radius: 16px; border: 1px solid #e1e8e1; }}
    h1 {{ color: #173c2c; margin-top: 0; font-size: 24px; }}
    h2 {{ color: #205239; font-size: 17px; margin-top: 22px; }}
    .confirm-box {{ background: #e9f4ec; border: 1px solid #b4dfc0; color: #173c2c; padding: 12px 14px; border-radius: 10px; margin-bottom: 16px; }}
    ol {{ padding-left: 20px; }}
    li {{ margin-bottom: 10px; }}
    a {{ color: #2d6a48; }}
  </style>
</head>
<body>
  <main>
    <h1>Veggie Vendor — User Data Deletion Instructions</h1>
    {confirmation_banner}
    <p>You can permanently delete your Veggie Vendor account and all associated personal data (profile, phone number, orders, stock entries, uploaded photos, and notification tokens) at any time.</p>
    <h2>How to Request Account &amp; Data Deletion</h2>
    <ol>
      <li><strong>In-App Request:</strong> Sign in to the Veggie Vendor web or Android app, open <em>Support &amp; Feedback</em>, select <strong>Account Support</strong>, and submit a request stating <em>"Delete my account and data"</em> with your registered phone number and role (Customer or Vendor).</li>
      <li><strong>WhatsApp / Direct Support:</strong> If you interacted via WhatsApp Cloud notifications or cannot sign in, reply requesting <em>account deletion</em> along with your registered phone number.</li>
      <li><strong>Deletion Scope &amp; Timeline:</strong> Verified requests delete your user account, vendor/customer profile, active device tokens, notification inbox, and stored uploads across SQL/MongoDB databases within <strong>7 days</strong>.</li>
    </ol>
    <p><a href="/privacy-policy">Read Privacy Policy</a></p>
  </main>
</body>
</html>"""
    return Response(html, status=200, mimetype="text/html")


@app.route("/api/meta/data-deletion", methods=["GET", "POST"])
@app.route("/data-deletion-callback", methods=["GET", "POST"])
def meta_data_deletion_callback():
    """Meta Platform Data Deletion Callback URL (verifies signed_request and returns status URL + code)."""
    base_url = (
        os.environ.get("PUBLIC_APP_URL", "").strip().rstrip("/")
        or request.host_url.rstrip("/")
    )
    if request.method == "GET":
        return jsonify({
            "status": "ok",
            "instructions_url": f"{base_url}/data-deletion",
        })

    app_secret = os.environ.get("WHATSAPP_APP_SECRET", "").strip()
    if not app_secret:
        return jsonify({
            "error": "meta_app_secret_unconfigured",
            "message": "WHATSAPP_APP_SECRET must be set to verify signed Meta deletion callbacks.",
        }), 503

    body = request.get_json(silent=True) or {}
    signed_req = str(
        request.form.get("signed_request")
        or (body.get("signed_request") if isinstance(body, dict) else "")
        or ""
    ).strip()
    parsed = parse_meta_signed_request(signed_req, app_secret)
    if parsed is None:
        return jsonify({"error": "invalid_signed_request"}), 400

    meta_uid = str(parsed.get("user_id") or "").strip()
    confirmation_code = f"vvdel_{secrets.token_hex(6)}"
    app.logger.info(
        "Meta data deletion callback received (meta_user_id=%r confirmation_code=%s)",
        meta_uid,
        confirmation_code,
    )
    try:
        db.session.add(
            SupportFeedback(
                user_name=f"Meta User {meta_uid}"[:120] if meta_uid else "Meta Deletion Callback",
                role="customer",
                category="account_deletion",
                subject=f"Meta deletion callback ({confirmation_code})",
                message=f"Automated Meta data deletion request received. Confirmation code: {confirmation_code}",
                page_context="meta-data-deletion-callback",
                status="received",
            )
        )
        db.session.commit()
    except Exception:
        db.session.rollback()

    return jsonify({
        "url": f"{base_url}/data-deletion?confirmation={confirmation_code}",
        "confirmation_code": confirmation_code,
    })


@app.get("/privacy-policy")
@app.get("/api/privacy-policy")
def privacy_policy():
    """Public Privacy Policy page for Meta App Review and Play Store compliance."""
    html = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Veggie Vendor — Privacy Policy</title>
  <style>
    body { font-family: system-ui, -apple-system, sans-serif; margin: 0; padding: 24px; background: #f5f7f3; color: #1d2b24; line-height: 1.6; }
    main { max-width: 720px; margin: 0 auto; background: #fff; padding: 28px; border-radius: 16px; border: 1px solid #e1e8e1; }
    h1 { color: #173c2c; margin-top: 0; font-size: 24px; }
    h2 { color: #205239; font-size: 17px; margin-top: 22px; }
    ul { padding-left: 20px; }
    li { margin-bottom: 8px; }
    a { color: #2d6a48; }
  </style>
</head>
<body>
  <main>
    <h1>Veggie Vendor — Privacy Policy</h1>
    <p>Veggie Vendor collects only the minimum data needed to operate local produce stalls, orders, stock management, and delivery/pickup alerts:</p>
    <ul>
      <li><strong>Account Information:</strong> Name, phone number, account role (Vendor or Customer), and optional stall GPS/opening hours.</li>
      <li><strong>Orders &amp; Ledger Data:</strong> Customer orders, tomorrow's pre-orders, daily stock logs, and vendor payment/credit notes.</li>
      <li><strong>User-Uploaded Media:</strong> Product photos, UPI QR images, and voice recordings submitted by users for bill scanning or voice catalog entry.</li>
      <li><strong>Notifications:</strong> Optional Firebase push tokens and WhatsApp/SMS order and OTP notifications.</li>
    </ul>
    <h2>Data Sharing &amp; Retention</h2>
    <p>We do not sell personal data. Phone numbers and order status are shared only between the customer and the selected vendor to fulfill orders, plus configured AI/messaging subprocessors when triggered by the user.</p>
    <h2>Account Deletion</h2>
    <p>To permanently delete your account and personal records, see our <a href="/data-deletion">Data Deletion Instructions</a>.</p>
  </main>
</body>
</html>"""
    return Response(html, status=200, mimetype="text/html")


@app.get("/api/app-version")
def app_version():
    """Latest mobile APK / web build metadata for in-app update prompts.
    ---
    tags:
      - System
    responses:
      200:
        description: Latest available app version metadata
    """
    return jsonify(
        get_app_version_info(
            allow_github_fetch=not bool(app.config.get("TESTING")),
            force_refresh=(request.args.get("fresh") == "1"),
        )
    )


@app.get("/api/health")
def health():
    """Health check.
    ---
    tags:
      - System
    responses:
      200:
        description: Service is up
    """
    return jsonify({
        "status": "ok",
        "version": get_repo_version(),
        "storage": get_storage_status(),
        "fcm_configured": is_fcm_configured(),
        "vision_enabled": is_vision_enabled(),
    })


if __name__ == "__main__":
    from migrations import run_migrations
    run_migrations(app)
    app.run(host="127.0.0.1", port=5000, debug=False, use_reloader=False)
