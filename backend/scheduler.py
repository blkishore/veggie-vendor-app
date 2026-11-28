"""Background sync/analytics scheduler with PostgreSQL advisory-lock coordination."""
from datetime import datetime, timezone
from sqlalchemy import text

from anomaly_detector import detect_vendor_anomalies
from knowledge_rag import seed_knowledge_base
from models import Vendor, db

ADVISORY_LOCK_KEY = 4281901


def run_nightly_analytics_job(flask_app) -> dict:
    """Acquire a Postgres advisory lock (when on PostgreSQL) so multi-worker deployments
    only run the nightly analytics & knowledge-sync job once per cycle."""
    with flask_app.app_context():
        dialect = db.engine.dialect.name
        locked = True
        if dialect == "postgresql":
            locked = bool(
                db.session.execute(
                    text("SELECT pg_try_advisory_lock(:k)"),
                    {"k": ADVISORY_LOCK_KEY},
                ).scalar()
            )
            if not locked:
                return {"skipped": True, "reason": "advisory_lock_held"}

        try:
            seeded_chunks = seed_knowledge_base()
            vendors = Vendor.query.all()
            anomaly_counts = {}
            for v in vendors:
                anomaly_counts[v.id] = len(detect_vendor_anomalies(v.id))
            return {
                "skipped": False,
                "ran_at": datetime.now(timezone.utc).isoformat(),
                "knowledge_chunks_seeded": seeded_chunks,
                "vendors_scanned": len(vendors),
                "anomalies_by_vendor": anomaly_counts,
            }
        finally:
            if dialect == "postgresql" and locked:
                db.session.execute(
                    text("SELECT pg_advisory_unlock(:k)"),
                    {"k": ADVISORY_LOCK_KEY},
                )
                db.session.commit()
