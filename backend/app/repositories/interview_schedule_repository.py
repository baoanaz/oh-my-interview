"""面试日程仓储"""

from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.interview_schedule import InterviewScheduleEntity


class InterviewScheduleRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def save(self, entity: InterviewScheduleEntity) -> InterviewScheduleEntity:
        self.session.add(entity)
        self.session.flush()
        return entity

    def find_by_id(self, schedule_id: int) -> InterviewScheduleEntity | None:
        return self.session.get(InterviewScheduleEntity, schedule_id)

    def list_all(self) -> list[InterviewScheduleEntity]:
        return list(
            self.session.scalars(
                select(InterviewScheduleEntity).order_by(
                    InterviewScheduleEntity.interview_time.asc(),
                    InterviewScheduleEntity.id.asc(),
                )
            ).all()
        )

    def list_by_status(self, status: str) -> list[InterviewScheduleEntity]:
        return list(
            self.session.scalars(
                select(InterviewScheduleEntity)
                .where(InterviewScheduleEntity.status == status)
                .order_by(
                    InterviewScheduleEntity.interview_time.asc(),
                    InterviewScheduleEntity.id.asc(),
                )
            ).all()
        )

    def list_by_time_between(
        self,
        start: datetime,
        end: datetime,
    ) -> list[InterviewScheduleEntity]:
        return list(
            self.session.scalars(
                select(InterviewScheduleEntity)
                .where(
                    InterviewScheduleEntity.interview_time >= start,
                    InterviewScheduleEntity.interview_time <= end,
                )
                .order_by(
                    InterviewScheduleEntity.interview_time.asc(),
                    InterviewScheduleEntity.id.asc(),
                )
            ).all()
        )

    def delete(self, schedule_id: int) -> bool:
        entity = self.find_by_id(schedule_id)
        if entity is None:
            return False
        self.session.delete(entity)
        self.session.flush()
        return True

    def update_expired_pending(
        self,
        cutoff: datetime,
        *,
        old_status: str = "PENDING",
        new_status: str = "CANCELLED",
    ) -> int:
        result = self.session.execute(
            update(InterviewScheduleEntity)
            .where(
                InterviewScheduleEntity.status == old_status,
                InterviewScheduleEntity.interview_time < cutoff,
            )
            .values(status=new_status, updated_at=cutoff)
        )
        self.session.flush()
        return int(result.rowcount or 0)
