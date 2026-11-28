"""Initial schema plus pgvector knowledge_chunks support.

Revision ID: 0001_initial_pgvector
Revises:
Create Date: 2026-11-28
"""
from alembic import op
import sqlalchemy as sa

revision = "0001_initial_pgvector"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
        inspector = sa.inspect(bind)
        if "knowledge_chunks" in inspector.get_table_names():
            cols = {c["name"] for c in inspector.get_columns("knowledge_chunks")}
            if "embedding_vec" not in cols:
                op.execute("ALTER TABLE knowledge_chunks ADD COLUMN embedding_vec vector(128)")


def downgrade() -> None:
    pass
