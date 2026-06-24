"""文字面试会话和答案实体"""

from datetime import UTC, datetime

from sqlalchemy import ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base_class import Base


class InterviewSessionEntity(Base):
    __tablename__ = "interview_sessions"
    __table_args__ = (
        Index("idx_interview_session_resume_created", "resume_id", "created_at"),
        Index("idx_interview_session_resume_status_created", "resume_id", "status", "created_at"),
        Index("idx_interview_session_skill_created", "skill_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    skill_id: Mapped[str] = mapped_column(String(64), nullable=False, default="java-backend")
    difficulty: Mapped[str] = mapped_column(String(16), nullable=False, default="mid")
    resume_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("resumes.id", ondelete="SET NULL"),
        nullable=True,
    )
    resume_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    total_questions: Mapped[int] = mapped_column(Integer, nullable=False)
    current_question_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="CREATED")
    questions_json: Mapped[str] = mapped_column(Text, nullable=False)
    overall_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    overall_feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    strengths_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    improvements_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    reference_answers_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    evaluate_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    evaluate_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    llm_provider: Mapped[str] = mapped_column(String(50), nullable=False, default="default")
    created_at: Mapped[datetime] = mapped_column(nullable=False, default=lambda: datetime.now(UTC))
    completed_at: Mapped[datetime | None] = mapped_column(nullable=True)

    resume = relationship("ResumeEntity", lazy="select")
    answers = relationship(
        "InterviewAnswerEntity",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="InterviewAnswerEntity.question_index",
        lazy="select",
    )


class InterviewAnswerEntity(Base):
    __tablename__ = "interview_answers"
    __table_args__ = (
        UniqueConstraint(
            "session_id",
            "question_index",
            name="uk_interview_answer_session_question",
        ),
        Index("idx_interview_answer_session_question", "session_id", "question_index"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("interview_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    question_index: Mapped[int] = mapped_column(Integer, nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str | None] = mapped_column(String(255), nullable=True)
    user_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    reference_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    key_points_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    answered_at: Mapped[datetime] = mapped_column(nullable=False, default=lambda: datetime.now(UTC))

    session = relationship("InterviewSessionEntity", back_populates="answers")
