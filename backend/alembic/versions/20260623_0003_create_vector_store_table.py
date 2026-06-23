"""create vector store table

Revision ID: 20260623_0003
Revises: 20260623_0002
Create Date: 2026-06-23 00:00:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector


revision: str = "20260623_0003"
down_revision: str | None = "20260623_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "vector_store",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column("embedding", Vector(1024), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.execute(
        "CREATE INDEX idx_vector_store_metadata_kb_id "
        "ON vector_store ((metadata->>'kb_id'))"
    )
    op.execute(
        "CREATE INDEX idx_vector_store_metadata_job_id "
        "ON vector_store ((metadata->>'kb_vector_job_id'))"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_vector_store_metadata_job_id")
    op.execute("DROP INDEX IF EXISTS idx_vector_store_metadata_kb_id")
    op.drop_table("vector_store")
