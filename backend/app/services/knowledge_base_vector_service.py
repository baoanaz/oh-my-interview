import re
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from app.core.errors import BusinessError, ErrorCode
from app.repositories.knowledge_base_vector_repository import (
    KnowledgeBaseVectorRepository,
    VectorSearchResult,
)
from app.services.llm_provider_service import ProviderRuntimeConfig


MAX_EMBEDDING_BATCH_SIZE = 10


class EmbeddingClient(Protocol):
    def embed_documents(
        self,
        runtime_config: ProviderRuntimeConfig,
        texts: list[str],
    ) -> list[list[float]]:
        ...


@dataclass(frozen=True)
class TextChunkingService:
    max_chunk_chars: int = 2800

    def split_text(self, content: str) -> list[str]:
        normalized = re.sub(r"\s+", " ", content).strip()
        if not normalized:
            return []

        chunks: list[str] = []
        current = ""
        for segment in self._segments(normalized):
            if not current:
                current = segment
                continue
            if len(current) + 1 + len(segment) <= self.max_chunk_chars:
                current = f"{current} {segment}"
                continue
            chunks.extend(self._split_oversized(current))
            current = segment
        if current:
            chunks.extend(self._split_oversized(current))
        return chunks

    def _segments(self, content: str) -> list[str]:
        return [
            segment.strip()
            for segment in re.split(r"(?<=[。！？.!?；;])\s+", content)
            if segment.strip()
        ]

    def _split_oversized(self, text: str) -> list[str]:
        if len(text) <= self.max_chunk_chars:
            return [text]
        return [
            text[index:index + self.max_chunk_chars].strip()
            for index in range(0, len(text), self.max_chunk_chars)
            if text[index:index + self.max_chunk_chars].strip()
        ]


class KnowledgeBaseVectorService:
    def __init__(
        self,
        vector_repository: KnowledgeBaseVectorRepository,
        *,
        embedding_client: EmbeddingClient,
        runtime_config_provider: Callable[[], ProviderRuntimeConfig],
        text_chunking_service: TextChunkingService | None = None,
        batch_size: int = MAX_EMBEDDING_BATCH_SIZE,
    ) -> None:
        self.vector_repository = vector_repository
        self.embedding_client = embedding_client
        self.runtime_config_provider = runtime_config_provider
        self.text_chunking_service = text_chunking_service or TextChunkingService()
        self.batch_size = min(max(batch_size, 1), MAX_EMBEDDING_BATCH_SIZE)

    def vectorize_and_store(self, knowledge_base_id: int, content: str) -> int:
        if knowledge_base_id is None:
            raise BusinessError(
                ErrorCode.KNOWLEDGE_BASE_VECTORIZATION_FAILED,
                "knowledgeBaseId不能为空",
            )

        chunks = self.text_chunking_service.split_text(content)
        if not chunks:
            raise BusinessError(ErrorCode.KNOWLEDGE_BASE_VECTORIZATION_FAILED, "知识库内容为空，无法向量化")

        job_id = str(uuid.uuid4())
        runtime_config = self.runtime_config_provider()
        try:
            for start in range(0, len(chunks), self.batch_size):
                batch = chunks[start:start + self.batch_size]
                embeddings = self.embedding_client.embed_documents(runtime_config, batch)
                self.vector_repository.add_pending_chunks(
                    knowledge_base_id=knowledge_base_id,
                    job_id=job_id,
                    chunks=batch,
                    embeddings=embeddings,
                    start_index=start,
                )
            self.vector_repository.session.flush()
            promoted_count = self.vector_repository.activate_vector_job(
                knowledge_base_id,
                job_id,
            )
            return promoted_count
        except Exception as exc:
            self.vector_repository.delete_by_vector_job_id(job_id)
            message = exc.message if isinstance(exc, BusinessError) else str(exc)
            raise BusinessError(
                ErrorCode.KNOWLEDGE_BASE_VECTORIZATION_FAILED,
                f"向量化知识库失败: {message}",
            ) from exc

    def delete_by_knowledge_base_id(self, knowledge_base_id: int) -> int:
        return self.vector_repository.delete_by_knowledge_base_id(knowledge_base_id)

    def similarity_search(
        self,
        *,
        query: str,
        knowledge_base_ids: Sequence[int] | None,
        top_k: int,
        min_score: float = 0.0,
    ) -> list[VectorSearchResult]:
        runtime_config = self.runtime_config_provider()
        embeddings = self.embedding_client.embed_documents(runtime_config, [query])
        if not embeddings:
            return []
        return self.vector_repository.similarity_search(
            query_embedding=embeddings[0],
            knowledge_base_ids=knowledge_base_ids,
            top_k=top_k,
            min_score=min_score,
        )
