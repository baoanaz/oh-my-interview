"""语音面试会话、消息和评估实体"""

from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base_class import Base


class VoiceInterviewSessionEntity(Base):
    __tablename__ = "voice_interview_sessions"
    __table_args__ = (
        Index("idx_voice_session_user_updated", "user_id", "updated_at"),
        Index("idx_voice_session_user_status_updated", "user_id", "status", "updated_at"),
        Index("idx_voice_session_evaluate_updated", "evaluate_status", "updated_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str | None] = mapped_column(String(64), nullable=True, default="default")
    role_type: Mapped[str] = mapped_column(String(255), nullable=False)
    skill_id: Mapped[str] = mapped_column(String(64), nullable=False, default="java-backend")
    difficulty: Mapped[str] = mapped_column(String(16), nullable=False, default="mid")
    custom_jd_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    resume_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    intro_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    tech_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    project_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    hr_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    llm_provider: Mapped[str | None] = mapped_column(String(50), nullable=True)
    current_phase: Mapped[str] = mapped_column(String(20), nullable=False, default="TECH")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="IN_PROGRESS")
    planned_duration: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    actual_duration: Mapped[int | None] = mapped_column(Integer, nullable=True)
    start_time: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(UTC),
    )
    end_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(UTC),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )
    paused_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    resumed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    evaluate_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    evaluate_error: Mapped[str | None] = mapped_column(String(500), nullable=True)

    messages = relationship(
        "VoiceInterviewMessageEntity",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="VoiceInterviewMessageEntity.sequence_num",
        lazy="select",
    )
    evaluation = relationship(
        "VoiceInterviewEvaluationEntity",
        back_populates="session",
        cascade="all, delete-orphan",
        uselist=False,
        lazy="select",
    )


class VoiceInterviewMessageEntity(Base):
    __tablename__ = "voice_interview_messages"
    __table_args__ = (
        Index("idx_voice_message_session_sequence", "session_id", "sequence_num"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("voice_interview_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    message_type: Mapped[str] = mapped_column(String(50), nullable=False)
    phase: Mapped[str | None] = mapped_column(String(20), nullable=True)
    user_recognized_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_generated_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(UTC),
    )
    sequence_num: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(UTC),
    )

    session = relationship("VoiceInterviewSessionEntity", back_populates="messages")


class VoiceInterviewEvaluationEntity(Base):
    __tablename__ = "voice_interview_evaluations"
    __table_args__ = (
        UniqueConstraint("session_id", name="uk_voice_evaluation_session"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("voice_interview_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    overall_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    overall_feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    question_evaluations_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    strengths_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    improvements_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    reference_answers_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    interviewer_role: Mapped[str | None] = mapped_column(String(255), nullable=True)
    interview_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(UTC),
    )

    session = relationship("VoiceInterviewSessionEntity", back_populates="evaluation")
