"""create voice interview tables

Revision ID: 20260624_0008
Revises: 20260624_0007
Create Date: 2026-06-24

"""
from alembic import op
import sqlalchemy as sa


revision = "20260624_0008"
down_revision = "20260624_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "voice_interview_sessions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=True),
        sa.Column("role_type", sa.String(length=255), nullable=False),
        sa.Column("skill_id", sa.String(length=64), nullable=False),
        sa.Column("difficulty", sa.String(length=16), nullable=False),
        sa.Column("custom_jd_text", sa.Text(), nullable=True),
        sa.Column("resume_id", sa.Integer(), nullable=True),
        sa.Column("intro_enabled", sa.Boolean(), nullable=False),
        sa.Column("tech_enabled", sa.Boolean(), nullable=False),
        sa.Column("project_enabled", sa.Boolean(), nullable=False),
        sa.Column("hr_enabled", sa.Boolean(), nullable=False),
        sa.Column("llm_provider", sa.String(length=50), nullable=True),
        sa.Column("current_phase", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("planned_duration", sa.Integer(), nullable=False),
        sa.Column("actual_duration", sa.Integer(), nullable=True),
        sa.Column("start_time", sa.DateTime(), nullable=False),
        sa.Column("end_time", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("paused_at", sa.DateTime(), nullable=True),
        sa.Column("resumed_at", sa.DateTime(), nullable=True),
        sa.Column("evaluate_status", sa.String(length=20), nullable=True),
        sa.Column("evaluate_error", sa.String(length=500), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_voice_session_user_updated",
        "voice_interview_sessions",
        ["user_id", "updated_at"],
    )
    op.create_index(
        "idx_voice_session_user_status_updated",
        "voice_interview_sessions",
        ["user_id", "status", "updated_at"],
    )
    op.create_index(
        "idx_voice_session_evaluate_updated",
        "voice_interview_sessions",
        ["evaluate_status", "updated_at"],
    )

    op.create_table(
        "voice_interview_messages",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("session_id", sa.Integer(), nullable=False),
        sa.Column("message_type", sa.String(length=50), nullable=False),
        sa.Column("phase", sa.String(length=20), nullable=True),
        sa.Column("user_recognized_text", sa.Text(), nullable=True),
        sa.Column("ai_generated_text", sa.Text(), nullable=True),
        sa.Column("timestamp", sa.DateTime(), nullable=False),
        sa.Column("sequence_num", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["session_id"], ["voice_interview_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_voice_message_session_sequence",
        "voice_interview_messages",
        ["session_id", "sequence_num"],
    )

    op.create_table(
        "voice_interview_evaluations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("session_id", sa.Integer(), nullable=False),
        sa.Column("overall_score", sa.Integer(), nullable=True),
        sa.Column("overall_feedback", sa.Text(), nullable=True),
        sa.Column("question_evaluations_json", sa.Text(), nullable=True),
        sa.Column("strengths_json", sa.Text(), nullable=True),
        sa.Column("improvements_json", sa.Text(), nullable=True),
        sa.Column("reference_answers_json", sa.Text(), nullable=True),
        sa.Column("interviewer_role", sa.String(length=255), nullable=True),
        sa.Column("interview_date", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["session_id"], ["voice_interview_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id", name="uk_voice_evaluation_session"),
    )


def downgrade() -> None:
    op.drop_table("voice_interview_evaluations")
    op.drop_index(
        "idx_voice_message_session_sequence",
        table_name="voice_interview_messages",
    )
    op.drop_table("voice_interview_messages")
    op.drop_index(
        "idx_voice_session_evaluate_updated",
        table_name="voice_interview_sessions",
    )
    op.drop_index(
        "idx_voice_session_user_status_updated",
        table_name="voice_interview_sessions",
    )
    op.drop_index(
        "idx_voice_session_user_updated",
        table_name="voice_interview_sessions",
    )
    op.drop_table("voice_interview_sessions")
