"""create interview tables

Revision ID: 20260623_0006
Revises: 20260623_0005
Create Date: 2026-06-23

"""
from alembic import op
import sqlalchemy as sa


revision = "20260623_0006"
down_revision = "20260623_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "interview_sessions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("session_id", sa.String(length=36), nullable=False),
        sa.Column("skill_id", sa.String(length=64), nullable=False),
        sa.Column("difficulty", sa.String(length=16), nullable=False),
        sa.Column("resume_id", sa.Integer(), nullable=True),
        sa.Column("resume_text", sa.Text(), nullable=True),
        sa.Column("total_questions", sa.Integer(), nullable=False),
        sa.Column("current_question_index", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("questions_json", sa.Text(), nullable=False),
        sa.Column("overall_score", sa.Integer(), nullable=True),
        sa.Column("overall_feedback", sa.Text(), nullable=True),
        sa.Column("strengths_json", sa.Text(), nullable=True),
        sa.Column("improvements_json", sa.Text(), nullable=True),
        sa.Column("reference_answers_json", sa.Text(), nullable=True),
        sa.Column("evaluate_status", sa.String(length=20), nullable=True),
        sa.Column("evaluate_error", sa.String(length=500), nullable=True),
        sa.Column("llm_provider", sa.String(length=50), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["resume_id"], ["resumes.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id"),
    )
    op.create_index(
        "idx_interview_session_resume_created",
        "interview_sessions",
        ["resume_id", "created_at"],
    )
    op.create_index(
        "idx_interview_session_resume_status_created",
        "interview_sessions",
        ["resume_id", "status", "created_at"],
    )
    op.create_index(
        "idx_interview_session_skill_created",
        "interview_sessions",
        ["skill_id", "created_at"],
    )

    op.create_table(
        "interview_answers",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("session_id", sa.Integer(), nullable=False),
        sa.Column("question_index", sa.Integer(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=255), nullable=True),
        sa.Column("user_answer", sa.Text(), nullable=True),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("feedback", sa.Text(), nullable=True),
        sa.Column("reference_answer", sa.Text(), nullable=True),
        sa.Column("key_points_json", sa.Text(), nullable=True),
        sa.Column("answered_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["session_id"], ["interview_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "session_id",
            "question_index",
            name="uk_interview_answer_session_question",
        ),
    )
    op.create_index(
        "idx_interview_answer_session_question",
        "interview_answers",
        ["session_id", "question_index"],
    )


def downgrade() -> None:
    op.drop_index("idx_interview_answer_session_question", table_name="interview_answers")
    op.drop_table("interview_answers")
    op.drop_index("idx_interview_session_skill_created", table_name="interview_sessions")
    op.drop_index("idx_interview_session_resume_status_created", table_name="interview_sessions")
    op.drop_index("idx_interview_session_resume_created", table_name="interview_sessions")
    op.drop_table("interview_sessions")
