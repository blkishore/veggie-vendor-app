import os
import sys

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["JWT_SECRET_KEY"] = "test-secret-key-at-least-32-bytes-long"
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LLM_PROVIDER"] = "deterministic"
os.environ["BEDROCK_EMBEDDING_MODEL_ID"] = ""

import pytest
from datetime import date, timedelta
from werkzeug.security import generate_password_hash

from app import app as flask_app
from models import db, User, Vendor, Buyer, Product, DailyStock
from security import reset_auth_rate_limits


@pytest.fixture
def app(tmp_path):
    reset_auth_rate_limits()
    flask_app.config.update(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "JWT_SECRET_KEY": "test-secret-key-at-least-32-bytes-long",
            "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        }
    )
    with flask_app.app_context():
        db.create_all()
        yield flask_app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def seeded(app):
    """A vendor, a buyer, one product, and 14 days of sales history —
    just enough for the demand predictor to have signal."""
    vendor = Vendor(name="Test Stall", phone="9000000000")
    buyer = Buyer(name="Test Buyer", phone="9000000001")
    tomato = Product(name="Tomato", unit="kg")
    db.session.add_all([vendor, buyer, tomato])
    db.session.commit()

    user_vendor = User(
        name="Test Stall",
        phone="9000000000",
        password_hash=generate_password_hash("vendorpass"),
        role="vendor",
    )
    user_buyer = User(
        name="Test Buyer",
        phone="9000000001",
        password_hash=generate_password_hash("buyerpass"),
        role="customer",
    )
    db.session.add_all([user_vendor, user_buyer])
    db.session.flush()
    vendor.user_id = user_vendor.id
    buyer.user_id = user_buyer.id
    db.session.commit()

    today = date.today()
    for days_ago in range(14, 0, -1):
        db.session.add(
            DailyStock(
                vendor_id=vendor.id,
                product_id=tomato.id,
                stock_date=today - timedelta(days=days_ago),
                purchased_qty=10,
                unit_cost=20,
                sold_qty=8,
                unit_price=30,
            )
        )
    db.session.commit()
    return {"vendor_id": vendor.id, "buyer_id": buyer.id, "product_id": tomato.id}
