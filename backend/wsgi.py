"""Production WSGI entrypoint that initializes databases safely."""
import os

from app import app, seed_demo_data
from migrations import run_migrations

run_migrations(app)
if os.environ.get("DEMO_SEED", "false").strip().lower() == "true":
    with app.app_context():
        seed_demo_data()
