"""
Database models for the Smart Vegetable Vendor Assistant.

Uses SQLite by default (zero setup for local dev) but every column here
is plain, portable SQL — switching to MySQL later is just a connection
string change in app.py (see the DATABASE_URL env var).
"""
from datetime import date, datetime, timezone
import secrets
from urllib.parse import quote_plus
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def default_produce_image_url(name: str | None, category: str | None = "vegetable") -> str:
    clean_name = (name or "Produce").strip() or "Produce"
    clean_cat = (category or "vegetable").strip().lower() or "vegetable"
    return f"/api/produce-image?name={quote_plus(clean_name)}&category={quote_plus(clean_cat)}"


class User(db.Model):
    __tablename__ = "users"
    __table_args__ = (
        db.UniqueConstraint("phone", "role", name="uq_users_phone_role"),
    )

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(20), nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False)  # vendor or customer
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc))

    buyer_profile = db.relationship("Buyer", backref="user", uselist=False)
    vendor_profile = db.relationship("Vendor", backref="user", uselist=False)

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "phone": self.phone,
            "role": self.role,
        }


class Vendor(db.Model):
    __tablename__ = "vendors"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), unique=True)
    name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(20), unique=True, nullable=False)
    location_lat = db.Column(db.Float)
    location_lng = db.Column(db.Float)
    cart_qr_code = db.Column(db.String(64), unique=True)  # printed on the cart
    # Basic availability and mobile vendor support
    available = db.Column(db.Boolean, default=True)
    is_mobile = db.Column(db.Boolean, default=False)
    # Simple opening hours string like "09:00-21:00" (daily) for MVP
    opening_hours = db.Column(db.String(64), default="09:00-21:00")
    category = db.Column(db.String(40), default="vegetable")
    rating = db.Column(db.Float, default=5.0)
    profile_photo = db.Column(db.String(200))
    trust_score = db.Column(db.Float, default=5.0)
    timezone = db.Column(db.String(64), default="Asia/Kolkata")
    upi_id = db.Column(db.String(100))
    payment_qr_url = db.Column(db.String(500))
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc))

    stock_entries = db.relationship("DailyStock", backref="vendor", lazy=True)
    demand_requests = db.relationship(
        "DemandRequest", backref="vendor", lazy=True)

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "name": self.name,
            "phone": self.phone,
            "cart_qr_code": self.cart_qr_code,
            "location_lat": self.location_lat,
            "location_lng": self.location_lng,
            "available": bool(self.available),
            "is_mobile": bool(self.is_mobile),
            "opening_hours": self.opening_hours,
            "category": self.category,
            "rating": float(self.rating) if self.rating is not None else None,
            "profile_photo": self.profile_photo,
            "trust_score": self.trust_score,
            "timezone": self.timezone,
            "upi_id": self.upi_id,
            "payment_qr_url": self.payment_qr_url,
        }


class Buyer(db.Model):
    __tablename__ = "buyers"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), unique=True)
    name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(20), unique=True, nullable=False)
    preferred_vendor_id = db.Column(db.Integer, db.ForeignKey("vendors.id"))
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "name": self.name,
            "phone": self.phone,
            "preferred_vendor_id": self.preferred_vendor_id,
        }


class Product(db.Model):
    __tablename__ = "products"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False, unique=True)
    name_ta = db.Column(db.String(80))  # Tamil script, for display only
    name_hi = db.Column(db.String(80))  # Hindi script, for display only
    # comma-separated Latin-script
    common_spellings = db.Column(db.String(200))
    # transliterations buyers actually type, e.g. "thakkali,thakkaali,tomato,tamatar"
    # This is what fuzzy text matching runs against — Tamil/Hindi script fields
    # above are for display, not matching, since they share no characters with
    # the Latin script a buyer types on a phone keyboard.
    unit = db.Column(db.String(10), default="kg")  # kg, bunch, piece
    category = db.Column(db.String(40), default="vegetable")

    def to_dict(self):
        cat = self.category or "vegetable"
        return {
            "id": self.id,
            "name": self.name,
            "name_ta": self.name_ta,
            "name_hi": self.name_hi,
            "common_spellings": self.common_spellings,
            "unit": self.unit,
            "category": cat,
            "default_image_url": default_produce_image_url(self.name, cat),
        }


class VendorProduct(db.Model):
    __tablename__ = "vendor_products"
    __table_args__ = (
        db.UniqueConstraint("vendor_id", "product_id", name="uq_vendor_product"),
    )

    id = db.Column(db.Integer, primary_key=True)
    vendor_id = db.Column(db.Integer, db.ForeignKey(
        "vendors.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey(
        "products.id"), nullable=False)
    price = db.Column(db.Float, nullable=False, default=0.0)
    available = db.Column(db.Boolean, default=True)
    stock = db.Column(db.Float, default=0)
    image_url = db.Column(db.String(500))

    product = db.relationship("Product")

    def to_dict(self):
        prod_name = self.product.name if self.product else None
        cat = (self.product.category if self.product else None) or "vegetable"
        default_url = default_produce_image_url(prod_name, cat)
        return {
            "id": self.id,
            "vendor_id": self.vendor_id,
            "product_id": self.product_id,
            "product_name": prod_name,
            "product_name_ta": self.product.name_ta if self.product else None,
            "product_name_hi": self.product.name_hi if self.product else None,
            "unit": self.product.unit if self.product else "unit",
            "category": cat,
            "price": self.price,
            "available": bool(self.available),
            "stock": self.stock,
            "image_url": self.image_url,
            "default_image_url": default_url,
            "effective_image_url": self.image_url or default_url,
        }


class DailyStock(db.Model):
    """One row per vendor+product+day: what was bought, at what cost,
    and how much sold, at what price. This is the source of the
    profit/loss calculation and the training data for demand prediction."""

    __tablename__ = "daily_stock"
    __table_args__ = (
        db.UniqueConstraint(
            "vendor_id", "product_id", "stock_date",
            name="uq_daily_stock_vendor_product_date",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    vendor_id = db.Column(db.Integer, db.ForeignKey(
        "vendors.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey(
        "products.id"), nullable=False)
    stock_date = db.Column(db.Date, nullable=False, default=date.today)

    purchased_qty = db.Column(db.Float, default=0)
    unit_cost = db.Column(db.Float, default=0)   # price vendor paid at mandi
    sold_qty = db.Column(db.Float, default=0)
    unit_price = db.Column(db.Float, default=0)  # price vendor sold at

    product = db.relationship("Product")

    @property
    def cost_total(self):
        return round(self.purchased_qty * self.unit_cost, 2)

    @property
    def revenue_total(self):
        return round(self.sold_qty * self.unit_price, 2)

    @property
    def profit(self):
        return round(self.revenue_total - self.cost_total, 2)

    @property
    def unsold_qty(self):
        return round(max(self.purchased_qty - self.sold_qty, 0), 2)

    def to_dict(self):
        return {
            "id": self.id,
            "vendor_id": self.vendor_id,
            "product_id": self.product_id,
            "product": self.product.name if self.product else None,
            "product_ta": self.product.name_ta if self.product else None,
            "product_hi": self.product.name_hi if self.product else None,
            "unit": self.product.unit if self.product else None,
            "stock_date": self.stock_date.isoformat(),
            "purchased_qty": self.purchased_qty,
            "unit_cost": self.unit_cost,
            "sold_qty": self.sold_qty,
            "unit_price": self.unit_price,
            "cost_total": self.cost_total,
            "revenue_total": self.revenue_total,
            "profit": self.profit,
            "unsold_qty": self.unsold_qty,
        }


class DemandRequest(db.Model):
    """A buyer's pre-order for a future date. This is what powers
    'Tomorrow's list' — the whole point of the demand-aggregation loop."""

    __tablename__ = "demand_requests"

    id = db.Column(db.Integer, primary_key=True)
    buyer_id = db.Column(db.Integer, db.ForeignKey(
        "buyers.id"), nullable=False)
    vendor_id = db.Column(db.Integer, db.ForeignKey(
        "vendors.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey(
        "products.id"), nullable=False)
    quantity = db.Column(db.Float, nullable=False)
    requested_for_date = db.Column(db.Date, nullable=False)
    # pending, confirmed, fulfilled, cancelled
    status = db.Column(db.String(20), default="pending")
    payment_status = db.Column(
        db.String(20), default="unpaid")  # unpaid, token_paid
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc))

    buyer = db.relationship("Buyer")
    product = db.relationship("Product")

    def to_dict(self):
        return {
            "id": self.id,
            "buyer_name": self.buyer.name if self.buyer else None,
            "vendor_id": self.vendor_id,
            "product_id": self.product_id,
            "product": self.product.name if self.product else None,
            "product_ta": self.product.name_ta if self.product else None,
            "product_hi": self.product.name_hi if self.product else None,
            "unit": self.product.unit if self.product else None,
            "quantity": self.quantity,
            "requested_for_date": self.requested_for_date.isoformat(),
            "status": self.status,
            "payment_status": self.payment_status,
        }


class Transaction(db.Model):
    __tablename__ = "transactions"

    id = db.Column(db.Integer, primary_key=True)
    vendor_id = db.Column(db.Integer, db.ForeignKey(
        "vendors.id"), nullable=False)
    buyer_id = db.Column(db.Integer, db.ForeignKey("buyers.id"))
    amount = db.Column(db.Float, nullable=False)
    mode = db.Column(db.String(20), default="upi")  # upi, cash
    timestamp = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            "id": self.id,
            "vendor_id": self.vendor_id,
            "buyer_id": self.buyer_id,
            "amount": self.amount,
            "mode": self.mode,
            "timestamp": self.timestamp.isoformat(),
        }


class Order(db.Model):
    __tablename__ = "orders"

    id = db.Column(db.Integer, primary_key=True)
    vendor_id = db.Column(db.Integer, db.ForeignKey(
        "vendors.id"), nullable=False)
    buyer_id = db.Column(db.Integer, db.ForeignKey("buyers.id"))
    total_amount = db.Column(db.Float, default=0)
    mode = db.Column(db.String(20), default="pickup")  # pickup, delivery
    # pending, accepted, fulfilled, cancelled
    status = db.Column(db.String(20), default="pending")
    tracking_code = db.Column(
        db.String(32),
        unique=True,
        index=True,
        default=lambda: f"VV{secrets.token_hex(4).upper()}",
    )
    delivery_stage = db.Column(db.String(40), default="placed")
    tracking_note = db.Column(db.String(240))
    tracking_updated_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc)
    )
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc))

    items = db.relationship("OrderItem", backref="order", lazy=True)
    events = db.relationship(
        "OrderEvent",
        backref="order",
        lazy=True,
        order_by="OrderEvent.created_at.asc(), OrderEvent.id.asc()",
    )
    buyer = db.relationship("Buyer")

    def to_dict(self):
        return {
            "id": self.id,
            "vendor_id": self.vendor_id,
            "buyer_id": self.buyer_id,
            "buyer_name": self.buyer.name if self.buyer else None,
            "total_amount": self.total_amount,
            "mode": self.mode,
            "status": self.status,
            "tracking_code": self.tracking_code,
            "tracking_url": f"/track/{self.tracking_code}" if self.tracking_code else None,
            "delivery_stage": self.delivery_stage or "placed",
            "tracking_note": self.tracking_note,
            "tracking_updated_at": self.tracking_updated_at.isoformat() if self.tracking_updated_at else None,
            "created_at": self.created_at.isoformat(),
            "items": [it.to_dict() for it in self.items],
        }


class OrderEvent(db.Model):
    """Granular delivery, payment, and message timeline event for live order tracking."""

    __tablename__ = "order_events"

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), nullable=False, index=True)
    stage = db.Column(db.String(40), nullable=False)
    title = db.Column(db.String(160), nullable=False)
    description = db.Column(db.Text)
    actor_role = db.Column(db.String(20), default="system")
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc)
    )

    def to_dict(self):
        return {
            "id": self.id,
            "order_id": self.order_id,
            "stage": self.stage,
            "title": self.title,
            "description": self.description,
            "actor_role": self.actor_role,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class OrderItem(db.Model):
    __tablename__ = "order_items"

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey(
        "orders.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey(
        "products.id"), nullable=False)
    quantity = db.Column(db.Float, nullable=False)
    unit_price = db.Column(db.Float, nullable=False)

    product = db.relationship("Product")

    def to_dict(self):
        return {
            "id": self.id,
            "order_id": self.order_id,
            "product_id": self.product_id,
            "product_name": self.product.name if self.product else None,
            "product_name_ta": self.product.name_ta if self.product else None,
            "product_name_hi": self.product.name_hi if self.product else None,
            "unit": self.product.unit if self.product else None,
            "quantity": self.quantity,
            "unit_price": self.unit_price,
        }


class VendorPhoto(db.Model):
    __tablename__ = "vendor_photos"

    id = db.Column(db.Integer, primary_key=True)
    vendor_id = db.Column(db.Integer, db.ForeignKey("vendors.id"), nullable=False)
    caption = db.Column(db.String(200))
    url = db.Column(db.String(500), nullable=False)
    filename = db.Column(db.String(255))
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc)
    )

    def to_dict(self):
        return {
            "id": self.id,
            "vendor_id": self.vendor_id,
            "caption": self.caption,
            "url": self.url,
            "created_at": self.created_at.isoformat(),
        }


class KnowledgeChunk(db.Model):
    """Chunked domain knowledge for Hybrid RAG (dense vector + full-text + RRF)."""

    __tablename__ = "knowledge_chunks"

    id = db.Column(db.Integer, primary_key=True)
    doc_id = db.Column(db.String(80), nullable=False)
    chunk_index = db.Column(db.Integer, nullable=False, default=0)
    title = db.Column(db.String(200), nullable=False)
    category = db.Column(db.String(60), nullable=False, default="general")
    content = db.Column(db.Text, nullable=False)
    embedding = db.Column(db.JSON)
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc)
    )

    def to_dict(self):
        return {
            "id": self.id,
            "doc_id": self.doc_id,
            "chunk_index": self.chunk_index,
            "title": self.title,
            "category": self.category,
            "content": self.content,
        }


class DeviceToken(db.Model):
    """FCM / mobile push notification registration token per user device."""

    __tablename__ = "device_tokens"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    role = db.Column(db.String(20), nullable=False)
    token = db.Column(db.String(512), unique=True, nullable=False)
    platform = db.Column(db.String(20), nullable=False, default="android")
    device_name = db.Column(db.String(120))
    updated_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc)
    )

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "role": self.role,
            "platform": self.platform,
            "device_name": self.device_name,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class NotificationMessage(db.Model):
    """Persistent in-app booking, order status, payment, and pre-order messages."""

    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    role = db.Column(db.String(20), nullable=False)
    category = db.Column(db.String(40), nullable=False, default="general")
    title = db.Column(db.String(160), nullable=False)
    body = db.Column(db.Text, nullable=False)
    order_id = db.Column(db.Integer)
    vendor_id = db.Column(db.Integer)
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    metadata_json = db.Column(db.JSON)
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc)
    )

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "role": self.role,
            "category": self.category,
            "title": self.title,
            "body": self.body,
            "order_id": self.order_id,
            "vendor_id": self.vendor_id,
            "is_read": bool(self.is_read),
            "metadata": self.metadata_json or {},
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class PasswordResetCode(db.Model):
    """Short-lived hashed OTP & ownership challenge state for account password resets."""

    __tablename__ = "password_reset_codes"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    phone = db.Column(db.String(20), nullable=False, index=True)
    code_hash = db.Column(db.String(255), nullable=False)
    otp_delivered = db.Column(db.Boolean, nullable=False, default=False)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    used = db.Column(db.Boolean, nullable=False, default=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc)
    )


class SupportFeedback(db.Model):
    """Customer and vendor support tickets, bug reports, and app suggestions."""

    __tablename__ = "support_feedback"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True, index=True)
    user_name = db.Column(db.String(120))
    user_phone = db.Column(db.String(30))
    role = db.Column(db.String(20), nullable=False, default="customer")
    category = db.Column(db.String(40), nullable=False, default="general")
    rating = db.Column(db.Integer)
    subject = db.Column(db.String(160))
    message = db.Column(db.Text, nullable=False)
    page_context = db.Column(db.String(120))
    status = db.Column(db.String(24), nullable=False, default="received")
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc)
    )

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "user_name": self.user_name,
            "user_phone": self.user_phone,
            "role": self.role,
            "category": self.category,
            "rating": self.rating,
            "subject": self.subject,
            "message": self.message,
            "page_context": self.page_context,
            "status": self.status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class CreditEntry(db.Model):
    """Customer credit ("udhaar") balance ledger tracked per vendor stall."""

    __tablename__ = "credit_entries"

    id = db.Column(db.Integer, primary_key=True)
    vendor_id = db.Column(db.Integer, db.ForeignKey("vendors.id"), nullable=False, index=True)
    customer_name = db.Column(db.String(120), nullable=False)
    customer_phone = db.Column(db.String(30))
    amount = db.Column(db.Float, nullable=False)
    note = db.Column(db.String(240))
    status = db.Column(db.String(20), nullable=False, default="unpaid")
    paid_mode = db.Column(db.String(20))
    paid_at = db.Column(db.DateTime)
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc)
    )

    def to_dict(self):
        return {
            "id": self.id,
            "vendor_id": self.vendor_id,
            "customer_name": self.customer_name,
            "customer_phone": self.customer_phone,
            "amount": self.amount,
            "note": self.note,
            "status": self.status,
            "paid_mode": self.paid_mode,
            "paid_at": self.paid_at.isoformat() if self.paid_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
