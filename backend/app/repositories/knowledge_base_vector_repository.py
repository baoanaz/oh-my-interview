import math
import uuid
from dataclasses import dataclass
from typing import Any, Sequence

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.knowledge_base_vector import VectorStoreEntry


@dataclass(frozen=True)
class VectorSearchResult:
    content: str
    metadata: dict[str, Any]
    score: float


class KnowledgeBaseVectorRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add_pending_chunks(
        self,
        *,
        knowledge_base_id: int,
        job_id: str,
        chunks: Sequence[str],
        embeddings: Sequence[Sequence[float]],
        start_index: int = 0,
    ) -> None:
        if len(chunks) != len(embeddings):
            raise ValueError("chunks and embeddings must have the same length")
        entries = [
            VectorStoreEntry(
                id=str(uuid.uuid4()),
                content=chunk,
                document_metadata={
                    "kb_id": self._pending_kb_id(knowledge_base_id, job_id),
                    "kb_target_id": str(knowledge_base_id),
                    "kb_vector_job_id": job_id,
                    "chunk_index": start_index + index,
                },
                embedding=[float(value) for value in embedding],
            )
            for index, (chunk, embedding) in enumerate(
                zip(chunks, embeddings, strict=True)
            )
        ]
        self.session.add_all(entries)

    def delete_by_knowledge_base_id(self, knowledge_base_id: int) -> int:
        if self._dialect_name() == "postgresql":
            result = self.session.execute(
                delete(VectorStoreEntry).where(
                    VectorStoreEntry.document_metadata["kb_id"].as_string()
                    == str(knowledge_base_id)
                )
            )
            return result.rowcount or 0

        deleted = 0
        for entry in self._all_entries():
            if self._metadata_kb_id(entry.document_metadata) == str(knowledge_base_id):
                self.session.delete(entry)
                deleted += 1
        return deleted

    def delete_by_vector_job_id(self, job_id: str) -> int:
        if self._dialect_name() == "postgresql":
            result = self.session.execute(
                delete(VectorStoreEntry).where(
                    VectorStoreEntry.document_metadata["kb_vector_job_id"].as_string() == job_id
                )
            )
            return result.rowcount or 0

        deleted = 0
        for entry in self._all_entries():
            if entry.document_metadata.get("kb_vector_job_id") == job_id:
                self.session.delete(entry)
                deleted += 1
        return deleted

    def promote_vector_job(self, knowledge_base_id: int, job_id: str) -> int:
        promoted = 0
        for entry in self._entries_by_vector_job_id(job_id):
            metadata = dict(entry.document_metadata)
            metadata["kb_id"] = str(knowledge_base_id)
            metadata.pop("kb_vector_job_id", None)
            metadata.pop("kb_target_id", None)
            entry.document_metadata = metadata
            promoted += 1
        return promoted

    def activate_vector_job(self, knowledge_base_id: int, job_id: str) -> int:
        self.delete_by_knowledge_base_id(knowledge_base_id)
        return self.promote_vector_job(knowledge_base_id, job_id)

    def list_by_knowledge_base_id(self, knowledge_base_id: int) -> list[VectorStoreEntry]:
        return [
            entry
            for entry in self._all_entries()
            if self._metadata_kb_id(entry.document_metadata) == str(knowledge_base_id)
        ]

    def similarity_search(
        self,
        *,
        query_embedding: Sequence[float],
        knowledge_base_ids: Sequence[int] | None,
        top_k: int,
        min_score: float = 0.0,
    ) -> list[VectorSearchResult]:
        if top_k <= 0:
            return []
        normalized_ids = [str(item) for item in knowledge_base_ids or []]
        if self._dialect_name() == "postgresql":
            return self._postgres_similarity_search(
                query_embedding=query_embedding,
                knowledge_base_ids=normalized_ids,
                top_k=top_k,
                min_score=min_score,
            )
        return self._python_similarity_search(
            query_embedding=query_embedding,
            knowledge_base_ids=normalized_ids,
            top_k=top_k,
            min_score=min_score,
        )

    def _postgres_similarity_search(
        self,
        *,
        query_embedding: Sequence[float],
        knowledge_base_ids: Sequence[str],
        top_k: int,
        min_score: float,
    ) -> list[VectorSearchResult]:
        distance = VectorStoreEntry.embedding.cosine_distance(
            list(query_embedding)
        ).label("distance")
        statement = select(VectorStoreEntry, distance).order_by(distance.asc()).limit(top_k)
        if knowledge_base_ids:
            statement = statement.where(
                VectorStoreEntry.document_metadata["kb_id"].as_string().in_(knowledge_base_ids)
            )
        if min_score > 0:
            statement = statement.where(distance <= 1 - min_score)
        rows = self.session.execute(statement).all()
        return [
            VectorSearchResult(
                content=entry.content,
                metadata=dict(entry.document_metadata),
                score=max(0.0, 1 - float(distance_value)),
            )
            for entry, distance_value in rows
        ]

    def _python_similarity_search(
        self,
        *,
        query_embedding: Sequence[float],
        knowledge_base_ids: Sequence[str],
        top_k: int,
        min_score: float,
    ) -> list[VectorSearchResult]:
        results = [
            VectorSearchResult(
                content=entry.content,
                metadata=dict(entry.document_metadata),
                score=self._cosine_similarity(query_embedding, entry.embedding),
            )
            for entry in self._all_entries()
            if not knowledge_base_ids
            or self._metadata_kb_id(entry.document_metadata) in knowledge_base_ids
        ]
        return [
            result
            for result in sorted(results, key=lambda item: item.score, reverse=True)
            if result.score >= min_score
        ][:top_k]

    def _entries_by_vector_job_id(self, job_id: str) -> list[VectorStoreEntry]:
        if self._dialect_name() == "postgresql":
            statement = select(VectorStoreEntry).where(
                VectorStoreEntry.document_metadata["kb_vector_job_id"].as_string() == job_id
            )
            return list(self.session.scalars(statement).all())
        return [
            entry
            for entry in self._all_entries()
            if entry.document_metadata.get("kb_vector_job_id") == job_id
        ]

    def _all_entries(self) -> list[VectorStoreEntry]:
        return list(self.session.scalars(select(VectorStoreEntry)).all())

    def _dialect_name(self) -> str:
        bind = self.session.get_bind()
        return bind.dialect.name

    @staticmethod
    def _pending_kb_id(knowledge_base_id: int, job_id: str) -> str:
        return f"pending:{knowledge_base_id}:{job_id}"

    @staticmethod
    def _metadata_kb_id(metadata: dict[str, Any]) -> str | None:
        value = metadata.get("kb_id")
        return str(value) if value is not None else None

    @staticmethod
    def _cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
        length = min(len(left), len(right))
        if length == 0:
            return 0.0
        dot = sum(float(left[index]) * float(right[index]) for index in range(length))
        left_norm = math.sqrt(sum(float(value) * float(value) for value in left[:length]))
        right_norm = math.sqrt(sum(float(value) * float(value) for value in right[:length]))
        if left_norm == 0 or right_norm == 0:
            return 0.0
        return dot / (left_norm * right_norm)
