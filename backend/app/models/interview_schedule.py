"""面试日程实体"""

from datetime import UTC, datetime

from sqlalchemy import DateTime, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base_class import Base


class InterviewScheduleEntity(Base):
    __tablename__ = "interview_schedule"
    __table_args__ = (
        Index("idx_interview_schedule_status", "status"),
        Index("idx_interview_schedule_time", "interview_time"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    company_name: Mapped[str] = mapped_column(String(255), nullable=False)
    position: Mapped[str] = mapped_column(String(255), nullable=False)
    interview_time: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    interview_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    meeting_link: Mapped[str | None] = mapped_column(Text, nullable=True)
    round_number: Mapped[int | None] = mapped_column(Integer, nullable=True, default=1)
    interviewer: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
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
