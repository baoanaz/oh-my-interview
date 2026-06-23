"""create rag chat tables

Revision ID: 20260623_0004
Revises: 20260623_0003
Create Date: 2026-06-23

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "20260623_0004"
down_revision = "20260623_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # rag_chat_sessions
    op.create_table(
        "rag_chat_sessions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="ACTIVE"),
        sa.Column("message_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_pinned", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_rag_session_updated", "rag_chat_sessions", ["updated_at"])

    # rag_chat_messages
    op.create_table(
        "rag_chat_messages",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("rag_chat_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("type", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False, server_default=""),
        sa.Column("message_order", sa.Integer(), nullable=False),
        sa.Column("completed", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_rag_message_session", "rag_chat_messages", ["session_id"])
    op.create_index("idx_rag_message_order", "rag_chat_messages", ["session_id", "message_order"])

    # rag_session_knowledge_bases (join table)
    op.create_table(
        "rag_session_knowledge_bases",
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("rag_chat_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("knowledge_base_id", sa.Integer(), sa.ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False),
        sa.PrimaryKeyConstraint("session_id", "knowledge_base_id"),
    )


def downgrade() -> None:
    op.drop_table("rag_session_knowledge_bases")
    op.drop_index("idx_rag_message_order", table_name="rag_chat_messages")
    op.drop_index("idx_rag_message_session", table_name="rag_chat_messages")
    op.drop_table("rag_chat_messages")
    op.drop_index("idx_rag_session_updated", table_name="rag_chat_sessions")
    op.drop_table("rag_chat_sessions")
