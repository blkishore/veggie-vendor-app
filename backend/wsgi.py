"""Production WSGI entrypoint that applies schema migrations cleanly."""
from app import app
from migrations import run_migrations

run_migrations(app)
