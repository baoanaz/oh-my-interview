from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator


class VectorStatus(StrEnum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class KnowledgeBaseItem(BaseModel):
    id: int
    name: str
    category: str | None = None
    originalFilename: str
    fileSize: int
    contentType: str
    uploadedAt: datetime
    lastAccessedAt: datetime
    accessCount: int
    questionCount: int
    vectorStatus: VectorStatus
    vectorError: str | None = None
    chunkCount: int


class KnowledgeBaseStats(BaseModel):
    totalCount: int
    totalQuestionCount: int
    totalAccessCount: int
    completedCount: int
    processingCount: int


class UploadKnowledgeBaseResponse(BaseModel):
    knowledgeBase: dict[str, object]
    storage: dict[str, object]
    duplicate: bool


class QueryRequest(BaseModel):
    knowledgeBaseIds: list[int] = Field(min_length=1)
    question: str = Field(min_length=1)

    @field_validator("question")
    @classmethod
    def validate_question_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("问题不能为空")
        return value


class QueryResponse(BaseModel):
    answer: str
    knowledgeBaseId: int
    knowledgeBaseName: str


class UpdateCategoryRequest(BaseModel):
    category: str | None = None
