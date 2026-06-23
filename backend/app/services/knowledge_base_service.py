from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app.core.errors import BusinessError, ErrorCode
from app.infrastructure.file_services import (
    ContentTypeDetectionService,
    DocumentParseService,
    FileHashService,
    FileValidationService,
    LocalFileStorageService,
)
from app.models.knowledge_base import KnowledgeBaseEntity
from app.repositories.knowledge_base_repository import KnowledgeBaseRepository
from collections.abc import Iterator

from app.schemas.knowledge_base import (
    KnowledgeBaseItem,
    KnowledgeBaseStats,
    QueryRequest,
    QueryResponse,
    UpdateCategoryRequest,
    VectorStatus,
)
from app.services.knowledge_base_query_service import KnowledgeBaseQueryService
from app.services.knowledge_base_vector_service import KnowledgeBaseVectorService


@dataclass(frozen=True)
class DownloadedKnowledgeBaseFile:
    filename: str
    content_type: str
    content: bytes


class KnowledgeBaseService:
    def __init__(
        self,
        repository: KnowledgeBaseRepository,
        *,
        storage_service: LocalFileStorageService,
        validation_service: FileValidationService | None = None,
        hash_service: FileHashService | None = None,
        content_type_detection_service: ContentTypeDetectionService | None = None,
        document_parse_service: DocumentParseService | None = None,
        vectorization_service: KnowledgeBaseVectorService | None = None,
        query_service: KnowledgeBaseQueryService | None = None,
    ) -> None:
        self.repository = repository
        self.storage_service = storage_service
        self.validation_service = validation_service or FileValidationService()
        self.hash_service = hash_service or FileHashService()
        self.content_type_detection_service = (
            content_type_detection_service or ContentTypeDetectionService()
        )
        self.document_parse_service = document_parse_service or DocumentParseService()
        self.vectorization_service = vectorization_service
        self.query_service = query_service

    def list_knowledge_bases(
        self,
        *,
        sort_by: str | None = None,
        vector_status: str | None = None,
    ) -> list[KnowledgeBaseItem]:
        return [
            self._to_item(entity)
            for entity in self.repository.list_all(
                vector_status=self._parse_vector_status(vector_status),
                sort_by=sort_by,
            )
        ]

    def get_knowledge_base(self, knowledge_base_id: int) -> KnowledgeBaseItem:
        return self._to_item(self._get_entity_or_throw(knowledge_base_id))

    def delete_knowledge_base(self, knowledge_base_id: int) -> None:
        entity = self._get_entity_or_throw(knowledge_base_id)
        storage_key = entity.storage_key
        if self.vectorization_service is not None:
            self.vectorization_service.delete_by_knowledge_base_id(knowledge_base_id)
        self.repository.delete(entity)
        self.storage_service.delete_knowledge_base(storage_key)

    def get_all_categories(self) -> list[str]:
        return self.repository.list_categories()

    def list_by_category(self, category: str | None) -> list[KnowledgeBaseItem]:
        return [
            self._to_item(entity)
            for entity in self.repository.list_by_category(category)
        ]

    def update_category(
        self,
        knowledge_base_id: int,
        request: UpdateCategoryRequest,
    ) -> None:
        entity = self._get_entity_or_throw(knowledge_base_id)
        normalized = request.category.strip() if request.category is not None else ""
        entity.category = normalized or None

    def search(self, keyword: str | None) -> list[KnowledgeBaseItem]:
        return [
            self._to_item(entity)
            for entity in self.repository.search(keyword)
        ]

    def get_statistics(self) -> KnowledgeBaseStats:
        return KnowledgeBaseStats(
            totalCount=self.repository.count(),
            totalQuestionCount=self.repository.sum_question_count(),
            totalAccessCount=self.repository.sum_access_count(),
            completedCount=self.repository.count_by_vector_status(VectorStatus.COMPLETED.value),
            processingCount=self.repository.count_by_vector_status(VectorStatus.PROCESSING.value),
        )

    def upload_knowledge_base(
        self,
        *,
        filename: str,
        content_type: str | None,
        content: bytes,
        name: str | None = None,
        category: str | None = None,
    ) -> dict[str, object]:
        detected_content_type = self.content_type_detection_service.detect_content_type(
            filename=filename,
            content_type=content_type,
            content=content,
        )
        self.validation_service.validate_knowledge_base_file(
            filename=filename,
            content_type=detected_content_type,
            content=content,
        )
        file_hash = self.hash_service.calculate_hash(content)
        existing = self.repository.get_by_file_hash(file_hash)
        if existing is not None:
            existing.access_count = (existing.access_count or 0) + 1
            existing.last_accessed_at = datetime.now()
            return self._upload_response(existing, content_length=0, duplicate=True)

        parsed_content = self.document_parse_service.parse_content(
            content=content,
            filename=filename,
            content_type=detected_content_type,
        )
        stored = self.storage_service.upload_knowledge_base(
            filename=filename,
            content=content,
        )
        entity = KnowledgeBaseEntity(
            file_hash=file_hash,
            name=self._resolve_knowledge_base_name(name, filename),
            category=self._normalize_optional_string(category),
            original_filename=Path(filename).name or "upload",
            file_size=len(content),
            content_type=detected_content_type,
            storage_key=stored.key,
            storage_url=stored.url,
            uploaded_at=datetime.now(),
            last_accessed_at=datetime.now(),
            access_count=1,
            question_count=0,
            vector_status=VectorStatus.PENDING.value,
            vector_error=None,
            chunk_count=0,
        )
        self.repository.add(entity)
        self.repository.flush()
        return self._upload_response(
            entity,
            content_length=len(parsed_content),
            duplicate=False,
        )

    def download_knowledge_base(self, knowledge_base_id: int) -> DownloadedKnowledgeBaseFile:
        entity = self._get_entity_or_throw(knowledge_base_id)
        if entity.storage_key is None or not entity.storage_key.strip():
            raise BusinessError(ErrorCode.STORAGE_DOWNLOAD_FAILED, "文件存储信息不存在")
        content = self.storage_service.download_file(entity.storage_key)
        return DownloadedKnowledgeBaseFile(
            filename=entity.original_filename,
            content_type=entity.content_type or "application/octet-stream",
            content=content,
        )

    def revectorize(self, knowledge_base_id: int) -> None:
        if self.vectorization_service is None:
            raise BusinessError(
                ErrorCode.KNOWLEDGE_BASE_VECTORIZATION_FAILED,
                "知识库向量化服务未初始化",
            )
        entity = self._get_entity_or_throw(knowledge_base_id)
        if entity.storage_key is None or not entity.storage_key.strip():
            raise BusinessError(ErrorCode.STORAGE_DOWNLOAD_FAILED, "文件存储信息不存在")

        raw_content = self.storage_service.download_file(entity.storage_key)
        parsed_content = self.document_parse_service.parse_content(
            content=raw_content,
            filename=entity.original_filename,
            content_type=entity.content_type,
        )
        entity.vector_status = VectorStatus.PROCESSING.value
        entity.vector_error = None
        self.repository.flush()
        try:
            chunk_count = self.vectorization_service.vectorize_and_store(
                knowledge_base_id,
                parsed_content,
            )
        except BusinessError as exc:
            entity.vector_status = VectorStatus.FAILED.value
            entity.vector_error = self._truncate_error(exc.message)
            entity.chunk_count = 0
            return
        entity.vector_status = VectorStatus.COMPLETED.value
        entity.vector_error = None
        entity.chunk_count = chunk_count

    def query_knowledge_base(self, request: QueryRequest) -> QueryResponse:
        if self.query_service is None:
            raise BusinessError(
                ErrorCode.KNOWLEDGE_BASE_QUERY_FAILED,
                "知识库查询服务未初始化",
            )
        return self.query_service.query_knowledge_base(request)

    def query_knowledge_base_stream(self, request: QueryRequest) -> Iterator[str]:
        if self.query_service is None:
            raise BusinessError(
                ErrorCode.KNOWLEDGE_BASE_QUERY_FAILED,
                "知识库查询服务未初始化",
            )
        return self.query_service.query_knowledge_base_stream(request)

    def _get_entity_or_throw(self, knowledge_base_id: int) -> KnowledgeBaseEntity:
        entity = self.repository.get(knowledge_base_id)
        if entity is None:
            raise BusinessError(ErrorCode.KNOWLEDGE_BASE_NOT_FOUND, "知识库不存在")
        return entity

    def _parse_vector_status(self, vector_status: str | None) -> str | None:
        if vector_status is None or not vector_status.strip():
            return None
        try:
            return VectorStatus(vector_status.strip().upper()).value
        except ValueError as exc:
            raise BusinessError(
                ErrorCode.BAD_REQUEST,
                f"无效的向量化状态: {vector_status}",
            ) from exc

    def _to_item(self, entity: KnowledgeBaseEntity) -> KnowledgeBaseItem:
        return KnowledgeBaseItem(
            id=entity.id,
            name=entity.name,
            category=entity.category,
            originalFilename=entity.original_filename,
            fileSize=entity.file_size or 0,
            contentType=entity.content_type or "",
            uploadedAt=entity.uploaded_at,
            lastAccessedAt=entity.last_accessed_at or entity.uploaded_at,
            accessCount=entity.access_count or 0,
            questionCount=entity.question_count or 0,
            vectorStatus=VectorStatus(entity.vector_status),
            vectorError=entity.vector_error,
            chunkCount=entity.chunk_count or 0,
        )

    def _upload_response(
        self,
        entity: KnowledgeBaseEntity,
        *,
        content_length: int,
        duplicate: bool,
    ) -> dict[str, object]:
        return {
            "knowledgeBase": {
                "id": entity.id,
                "name": entity.name,
                "category": entity.category or "",
                "fileSize": entity.file_size or 0,
                "contentLength": content_length,
                "vectorStatus": entity.vector_status,
            },
            "storage": {
                "fileKey": entity.storage_key or "",
                "fileUrl": entity.storage_url or "",
            },
            "duplicate": duplicate,
        }

    def _resolve_knowledge_base_name(self, name: str | None, filename: str) -> str:
        normalized = self._normalize_optional_string(name)
        if normalized is not None:
            return normalized
        file_name = Path(filename).name
        stem = Path(file_name).stem
        return stem or "未命名知识库"

    def _normalize_optional_string(self, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

    @staticmethod
    def _truncate_error(message: str) -> str:
        return message[:500]
