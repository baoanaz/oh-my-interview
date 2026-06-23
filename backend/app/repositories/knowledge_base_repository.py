from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.knowledge_base import KnowledgeBaseEntity


class KnowledgeBaseRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, knowledge_base: KnowledgeBaseEntity) -> KnowledgeBaseEntity:
        self.session.add(knowledge_base)
        return knowledge_base

    def get(self, knowledge_base_id: int) -> KnowledgeBaseEntity | None:
        return self.session.get(KnowledgeBaseEntity, knowledge_base_id)

    def get_by_file_hash(self, file_hash: str) -> KnowledgeBaseEntity | None:
        statement = select(KnowledgeBaseEntity).where(KnowledgeBaseEntity.file_hash == file_hash)
        return self.session.scalar(statement)

    def list_by_ids(self, knowledge_base_ids: Sequence[int]) -> list[KnowledgeBaseEntity]:
        if not knowledge_base_ids:
            return []
        statement = select(KnowledgeBaseEntity).where(KnowledgeBaseEntity.id.in_(knowledge_base_ids))
        entities = list(self.session.scalars(statement).all())
        entity_map = {entity.id: entity for entity in entities}
        return [
            entity_map[knowledge_base_id]
            for knowledge_base_id in knowledge_base_ids
            if knowledge_base_id in entity_map
        ]

    def flush(self) -> None:
        self.session.flush()

    def delete(self, knowledge_base: KnowledgeBaseEntity) -> None:
        self.session.delete(knowledge_base)

    def list_all(
        self,
        *,
        vector_status: str | None = None,
        sort_by: str | None = None,
    ) -> list[KnowledgeBaseEntity]:
        statement = select(KnowledgeBaseEntity)
        if vector_status is not None:
            statement = statement.where(KnowledgeBaseEntity.vector_status == vector_status)
        statement = statement.order_by(*self._sort_columns(sort_by))
        return list(self.session.scalars(statement).all())

    def list_categories(self) -> list[str]:
        statement = (
            select(KnowledgeBaseEntity.category)
            .where(KnowledgeBaseEntity.category.is_not(None))
            .distinct()
            .order_by(KnowledgeBaseEntity.category.asc())
        )
        return [
            category
            for category in self.session.scalars(statement).all()
            if category is not None
        ]

    def list_by_category(self, category: str | None) -> list[KnowledgeBaseEntity]:
        statement = select(KnowledgeBaseEntity)
        if category is None or not category.strip():
            statement = statement.where(KnowledgeBaseEntity.category.is_(None))
        else:
            statement = statement.where(KnowledgeBaseEntity.category == category.strip())
        statement = statement.order_by(KnowledgeBaseEntity.uploaded_at.desc())
        return list(self.session.scalars(statement).all())

    def search(self, keyword: str | None) -> list[KnowledgeBaseEntity]:
        normalized = keyword.strip() if keyword is not None else ""
        if not normalized:
            return self.list_all()
        pattern = f"%{normalized.lower()}%"
        statement = (
            select(KnowledgeBaseEntity)
            .where(
                func.lower(KnowledgeBaseEntity.name).like(pattern)
                | func.lower(KnowledgeBaseEntity.original_filename).like(pattern)
            )
            .order_by(KnowledgeBaseEntity.uploaded_at.desc())
        )
        return list(self.session.scalars(statement).all())

    def count(self) -> int:
        return self.session.scalar(select(func.count()).select_from(KnowledgeBaseEntity)) or 0

    def sum_question_count(self) -> int:
        return self.session.scalar(
            select(func.coalesce(func.sum(KnowledgeBaseEntity.question_count), 0))
        ) or 0

    def sum_access_count(self) -> int:
        return self.session.scalar(
            select(func.coalesce(func.sum(KnowledgeBaseEntity.access_count), 0))
        ) or 0

    def count_by_vector_status(self, vector_status: str) -> int:
        statement = (
            select(func.count())
            .select_from(KnowledgeBaseEntity)
            .where(KnowledgeBaseEntity.vector_status == vector_status)
        )
        return self.session.scalar(statement) or 0

    def increment_question_counts(self, knowledge_base_ids: Sequence[int]) -> None:
        seen: set[int] = set()
        for entity in self.list_by_ids(knowledge_base_ids):
            if entity.id in seen:
                continue
            entity.question_count = (entity.question_count or 0) + 1
            seen.add(entity.id)

    def list_names_by_ids(self, knowledge_base_ids: Sequence[int]) -> list[str]:
        return [entity.name for entity in self.list_by_ids(knowledge_base_ids)]

    def _sort_columns(self, sort_by: str | None) -> tuple[object, ...]:
        normalized = sort_by.strip().lower() if sort_by is not None else "time"
        if normalized == "size":
            return (KnowledgeBaseEntity.file_size.desc(), KnowledgeBaseEntity.uploaded_at.desc())
        if normalized == "access":
            return (KnowledgeBaseEntity.access_count.desc(), KnowledgeBaseEntity.uploaded_at.desc())
        if normalized == "question":
            return (KnowledgeBaseEntity.question_count.desc(), KnowledgeBaseEntity.uploaded_at.desc())
        return (KnowledgeBaseEntity.uploaded_at.desc(),)
