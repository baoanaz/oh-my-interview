"""create interview schedule table

Revision ID: 20260624_0007
Revises: 20260623_0006
Create Date: 2026-06-24

"""
from alembic import op
import sqlalchemy as sa


revision = "20260624_0007"
down_revision = "20260623_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "interview_schedule",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("company_name", sa.String(length=255), nullable=False),
        sa.Column("position", sa.String(length=255), nullable=False),
        sa.Column("interview_time", sa.DateTime(), nullable=False),
        sa.Column("interview_type", sa.String(length=20), nullable=True),
        sa.Column("meeting_link", sa.Text(), nullable=True),
        sa.Column("round_number", sa.Integer(), nullable=True),
        sa.Column("interviewer", sa.String(length=255), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_interview_schedule_status",
        "interview_schedule",
        ["status"],
    )
    op.create_index(
        "idx_interview_schedule_time",
        "interview_schedule",
        ["interview_time"],
    )


def downgrade() -> None:
    op.drop_index("idx_interview_schedule_time", table_name="interview_schedule")
    op.drop_index("idx_interview_schedule_status", table_name="interview_schedule")
    op.drop_table("interview_schedule")
