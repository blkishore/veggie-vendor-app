"""Production WSGI entrypoint that initializes and migrates databases safely."""
from app import app, seed_demo_data
from migrations import run_migrations

run_migrations(app)
with app.app_context():
    seed_demo_data()
