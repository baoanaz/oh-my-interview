from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base_class import Base

# 多对多关联表：会话 <-> 知识库
rag_session_knowledge_bases = Table(
    "rag_session_knowledge_bases",
    Base.metadata,
    Column("session_id", Integer, ForeignKey("rag_chat_sessions.id", ondelete="CASCADE"), primary_key=True),
    Column("knowledge_base_id", Integer, ForeignKey("knowledge_bases.id", ondelete="CASCADE"), primary_key=True),
)


class RagChatSessionEntity(Base):
    __tablename__ = "rag_chat_sessions"
    __table_args__ = (
        Index("idx_rag_session_updated", "updated_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ACTIVE")
    message_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    # 多对多：会话关联的知识库
    knowledge_bases = relationship(
        "KnowledgeBaseEntity",
        secondary=rag_session_knowledge_bases,
        lazy="selectin",
    )

    # 一对多：会话的消息
    messages = relationship(
        "RagChatMessageEntity",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="RagChatMessageEntity.message_order",
        lazy="select",
    )

    def get_knowledge_base_ids(self) -> list[int]:
        return [kb.id for kb in self.knowledge_bases]


class RagChatMessageEntity(Base):
    __tablename__ = "rag_chat_messages"
    __table_args__ = (
        Index("idx_rag_message_session", "session_id"),
        Index("idx_rag_message_order", "session_id", "message_order"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("rag_chat_sessions.id", ondelete="CASCADE"), nullable=False
    )
    type: Mapped[str] = mapped_column(String(20), nullable=False)  # "user" or "assistant"
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    message_order: Mapped[int] = mapped_column(Integer, nullable=False)
    completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    session = relationship("RagChatSessionEntity", back_populates="messages")
