"""文字面试仓储"""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.interview import InterviewAnswerEntity, InterviewSessionEntity


class InterviewSessionRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def save(self, entity: InterviewSessionEntity) -> InterviewSessionEntity:
        self.session.add(entity)
        self.session.flush()
        return entity

    def get_by_session_id(self, session_id: str) -> InterviewSessionEntity | None:
        return self.session.scalar(
            select(InterviewSessionEntity).where(
                InterviewSessionEntity.session_id == session_id
            )
        )

    def get_with_answers(self, session_id: str) -> InterviewSessionEntity | None:
        return self.session.execute(
            select(InterviewSessionEntity)
            .options(
                joinedload(InterviewSessionEntity.answers),
                joinedload(InterviewSessionEntity.resume),
            )
            .where(InterviewSessionEntity.session_id == session_id)
        ).unique().scalar_one_or_none()

    def list_all(self) -> list[InterviewSessionEntity]:
        return list(
            self.session.scalars(
                select(InterviewSessionEntity).order_by(
                    InterviewSessionEntity.created_at.desc()
                )
            ).all()
        )

    def find_unfinished_by_resume_id(
        self,
        resume_id: int,
    ) -> InterviewSessionEntity | None:
        return self.session.scalar(
            select(InterviewSessionEntity)
            .where(
                InterviewSessionEntity.resume_id == resume_id,
                InterviewSessionEntity.status.in_(["CREATED", "IN_PROGRESS"]),
            )
            .order_by(InterviewSessionEntity.created_at.desc())
            .limit(1)
        )

    def update_questions_json(self, entity: InterviewSessionEntity, questions_json: str) -> None:
        entity.questions_json = questions_json
        self.session.flush()

    def update_current_question_index(self, entity: InterviewSessionEntity, index: int) -> None:
        entity.current_question_index = index
        self.session.flush()

    def update_status(
        self,
        entity: InterviewSessionEntity,
        status: str,
        *,
        completed: bool = False,
    ) -> None:
        entity.status = status
        if completed:
            entity.completed_at = datetime.now(UTC)
        self.session.flush()

    def update_evaluate_status(
        self,
        entity: InterviewSessionEntity,
        status: str | None,
        error: str | None = None,
    ) -> None:
        entity.evaluate_status = status
        entity.evaluate_error = error[:500] if error else None
        self.session.flush()

    def delete(self, session_id: str) -> bool:
        entity = self.get_by_session_id(session_id)
        if entity is None:
            return False
        self.session.delete(entity)
        self.session.flush()
        return True


class InterviewAnswerRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def find_by_session_and_question(
        self,
        session_entity_id: int,
        question_index: int,
    ) -> InterviewAnswerEntity | None:
        return self.session.scalar(
            select(InterviewAnswerEntity).where(
                InterviewAnswerEntity.session_id == session_entity_id,
                InterviewAnswerEntity.question_index == question_index,
            )
        )

    def list_by_session_id(self, session_entity_id: int) -> list[InterviewAnswerEntity]:
        return list(
            self.session.scalars(
                select(InterviewAnswerEntity)
                .where(InterviewAnswerEntity.session_id == session_entity_id)
                .order_by(InterviewAnswerEntity.question_index.asc())
            ).all()
        )

    def save_answer(
        self,
        session_entity: InterviewSessionEntity,
        *,
        question_index: int,
        question: str,
        category: str | None,
        user_answer: str | None,
        score: int | None = None,
        feedback: str | None = None,
        reference_answer: str | None = None,
        key_points_json: str | None = None,
    ) -> InterviewAnswerEntity:
        entity = self.find_by_session_and_question(session_entity.id, question_index)
        if entity is None:
            entity = InterviewAnswerEntity(
                session=session_entity,
                question_index=question_index,
                question=question,
                category=category,
            )
            self.session.add(entity)
        entity.question = question
        entity.category = category
        entity.user_answer = user_answer
        entity.score = score
        entity.feedback = feedback
        entity.reference_answer = reference_answer
        entity.key_points_json = key_points_json
        entity.answered_at = datetime.now(UTC)
        self.session.flush()
        return entity
