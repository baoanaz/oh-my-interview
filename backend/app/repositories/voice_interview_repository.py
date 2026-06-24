"""语音面试仓储"""

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.voice_interview import (
    VoiceInterviewEvaluationEntity,
    VoiceInterviewMessageEntity,
    VoiceInterviewSessionEntity,
)


class VoiceInterviewSessionRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def save(self, entity: VoiceInterviewSessionEntity) -> VoiceInterviewSessionEntity:
        self.session.add(entity)
        self.session.flush()
        return entity

    def find_by_id(self, session_id: int) -> VoiceInterviewSessionEntity | None:
        return self.session.get(VoiceInterviewSessionEntity, session_id)

    def exists_by_id(self, session_id: int) -> bool:
        return self.find_by_id(session_id) is not None

    def list_by_user(
        self,
        user_id: str,
        status: str | None = None,
    ) -> list[VoiceInterviewSessionEntity]:
        stmt = select(VoiceInterviewSessionEntity).where(
            VoiceInterviewSessionEntity.user_id == user_id
        )
        if status:
            stmt = stmt.where(VoiceInterviewSessionEntity.status == status)
        stmt = stmt.order_by(
            VoiceInterviewSessionEntity.updated_at.desc(),
            VoiceInterviewSessionEntity.id.desc(),
        )
        return list(self.session.scalars(stmt).all())

    def delete(self, session_id: int) -> bool:
        entity = self.find_by_id(session_id)
        if entity is None:
            return False
        self.session.delete(entity)
        self.session.flush()
        return True


class VoiceInterviewMessageRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def save(self, entity: VoiceInterviewMessageEntity) -> VoiceInterviewMessageEntity:
        self.session.add(entity)
        self.session.flush()
        return entity

    def list_by_session_id(self, session_id: int) -> list[VoiceInterviewMessageEntity]:
        return list(
            self.session.scalars(
                select(VoiceInterviewMessageEntity)
                .where(VoiceInterviewMessageEntity.session_id == session_id)
                .order_by(VoiceInterviewMessageEntity.sequence_num.asc())
            ).all()
        )

    def count_by_session_id(self, session_id: int) -> int:
        return int(
            self.session.scalar(
                select(func.count(VoiceInterviewMessageEntity.id)).where(
                    VoiceInterviewMessageEntity.session_id == session_id
                )
            )
            or 0
        )

    def find_latest_unanswered_question(
        self,
        session_id: int,
    ) -> VoiceInterviewMessageEntity | None:
        return self.session.scalar(
            select(VoiceInterviewMessageEntity)
            .where(
                VoiceInterviewMessageEntity.session_id == session_id,
                VoiceInterviewMessageEntity.user_recognized_text.is_(None),
                VoiceInterviewMessageEntity.ai_generated_text.is_not(None),
            )
            .order_by(VoiceInterviewMessageEntity.sequence_num.desc())
            .limit(1)
        )

    def delete_by_session_id(self, session_id: int) -> None:
        self.session.execute(
            delete(VoiceInterviewMessageEntity).where(
                VoiceInterviewMessageEntity.session_id == session_id
            )
        )
        self.session.flush()


class VoiceInterviewEvaluationRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def save(
        self,
        entity: VoiceInterviewEvaluationEntity,
    ) -> VoiceInterviewEvaluationEntity:
        self.session.add(entity)
        self.session.flush()
        return entity

    def find_by_session_id(
        self,
        session_id: int,
    ) -> VoiceInterviewEvaluationEntity | None:
        return self.session.scalar(
            select(VoiceInterviewEvaluationEntity).where(
                VoiceInterviewEvaluationEntity.session_id == session_id
            )
        )

    def delete_by_session_id(self, session_id: int) -> None:
        entity = self.find_by_session_id(session_id)
        if entity is not None:
            self.session.delete(entity)
            self.session.flush()
