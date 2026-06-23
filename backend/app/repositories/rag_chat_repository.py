from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, joinedload

from app.models.knowledge_base import KnowledgeBaseEntity
from app.models.rag_chat import (
    RagChatMessageEntity,
    RagChatSessionEntity,
    rag_session_knowledge_bases,
)


class RagChatSessionRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create(
        self,
        title: str,
        knowledge_base_ids: list[int],
    ) -> RagChatSessionEntity:
        now = datetime.now(UTC)
        entity = RagChatSessionEntity(
            title=title,
            status="ACTIVE",
            message_count=0,
            is_pinned=False,
            created_at=now,
            updated_at=now,
        )
        if knowledge_base_ids:
            kbs = self.session.execute(
                select(KnowledgeBaseEntity).where(KnowledgeBaseEntity.id.in_(knowledge_base_ids))
            ).scalars().all()
            entity.knowledge_bases = list(kbs)
        self.session.add(entity)
        self.session.flush()
        return entity

    def get(self, session_id: int) -> RagChatSessionEntity | None:
        return self.session.execute(
            select(RagChatSessionEntity)
            .options(joinedload(RagChatSessionEntity.knowledge_bases))
            .where(RagChatSessionEntity.id == session_id)
        ).unique().scalar_one_or_none()

    def get_with_messages(self, session_id: int) -> RagChatSessionEntity | None:
        return self.session.execute(
            select(RagChatSessionEntity)
            .options(
                joinedload(RagChatSessionEntity.knowledge_bases),
                joinedload(RagChatSessionEntity.messages),
            )
            .where(RagChatSessionEntity.id == session_id)
        ).unique().scalar_one_or_none()

    def list_all(self) -> list[RagChatSessionEntity]:
        return list(self.session.execute(
            select(RagChatSessionEntity)
            .options(joinedload(RagChatSessionEntity.knowledge_bases))
            .order_by(RagChatSessionEntity.is_pinned.desc(), RagChatSessionEntity.updated_at.desc())
        ).unique().scalars().all())

    def update_title(self, session_id: int, title: str) -> RagChatSessionEntity | None:
        entity = self.get(session_id)
        if entity is not None:
            entity.title = title
            entity.updated_at = datetime.now(UTC)
            self.session.flush()
        return entity

    def toggle_pin(self, session_id: int) -> RagChatSessionEntity | None:
        entity = self.get(session_id)
        if entity is not None:
            entity.is_pinned = not entity.is_pinned
            entity.updated_at = datetime.now(UTC)
            self.session.flush()
        return entity

    def update_knowledge_bases(
        self,
        session_id: int,
        knowledge_base_ids: list[int],
    ) -> RagChatSessionEntity | None:
        entity = self.get(session_id)
        if entity is None:
            return None
        kbs = self.session.execute(
            select(KnowledgeBaseEntity).where(KnowledgeBaseEntity.id.in_(knowledge_base_ids))
        ).scalars().all()
        entity.knowledge_bases = list(kbs)
        entity.updated_at = datetime.now(UTC)
        self.session.flush()
        return entity

    def delete(self, session_id: int) -> bool:
        entity = self.get(session_id)
        if entity is None:
            return False
        self.session.delete(entity)
        self.session.flush()
        return True

    def increment_message_count(self, session_id: int, delta: int = 1) -> None:
        entity = self.get(session_id)
        if entity is not None:
            entity.message_count += delta
            entity.updated_at = datetime.now(UTC)
            self.session.flush()


class RagChatMessageRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create(
        self,
        session_id: int,
        message_type: str,
        content: str,
        message_order: int,
        completed: bool = True,
    ) -> RagChatMessageEntity:
        now = datetime.now(UTC)
        entity = RagChatMessageEntity(
            session_id=session_id,
            type=message_type,
            content=content,
            message_order=message_order,
            completed=completed,
            created_at=now,
            updated_at=now,
        )
        self.session.add(entity)
        self.session.flush()
        return entity

    def get(self, message_id: int) -> RagChatMessageEntity | None:
        return self.session.get(RagChatMessageEntity, message_id)

    def list_by_session(self, session_id: int) -> list[RagChatMessageEntity]:
        return list(self.session.execute(
            select(RagChatMessageEntity)
            .where(RagChatMessageEntity.session_id == session_id)
            .order_by(RagChatMessageEntity.message_order.asc())
        ).scalars().all())

    def list_recent_completed(self, session_id: int, limit: int) -> list[RagChatMessageEntity]:
        return list(self.session.execute(
            select(RagChatMessageEntity)
            .where(
                RagChatMessageEntity.session_id == session_id,
                RagChatMessageEntity.completed.is_(True),
            )
            .order_by(RagChatMessageEntity.message_order.desc())
            .limit(limit)
        ).scalars().all())

    def complete(self, message_id: int, content: str) -> RagChatMessageEntity | None:
        entity = self.get(message_id)
        if entity is not None:
            entity.content = content
            entity.completed = True
            entity.updated_at = datetime.now(UTC)
            self.session.flush()
        return entity
