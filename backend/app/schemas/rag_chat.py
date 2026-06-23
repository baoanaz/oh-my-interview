from datetime import datetime

from pydantic import BaseModel, Field, field_validator


# ========== Request DTOs ==========


class CreateSessionRequest(BaseModel):
    knowledgeBaseIds: list[int] = Field(min_length=1)
    title: str | None = None


class SendMessageRequest(BaseModel):
    question: str = Field(min_length=1)

    @field_validator("question")
    @classmethod
    def validate_question_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("问题不能为空")
        return value


class UpdateTitleRequest(BaseModel):
    title: str = Field(min_length=1)

    @field_validator("title")
    @classmethod
    def validate_title_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("标题不能为空")
        return value


class UpdateKnowledgeBasesRequest(BaseModel):
    knowledgeBaseIds: list[int] = Field(min_length=1)


# ========== Response DTOs ==========


class SessionDTO(BaseModel):
    id: int
    title: str
    knowledgeBaseIds: list[int]
    createdAt: datetime


class SessionListItemDTO(BaseModel):
    id: int
    title: str
    messageCount: int
    knowledgeBaseNames: list[str]
    updatedAt: datetime
    isPinned: bool


class KnowledgeBaseItemDTO(BaseModel):
    id: int
    name: str
    originalFilename: str
    fileSize: int
    contentType: str
    uploadedAt: datetime
    lastAccessedAt: datetime
    accessCount: int
    questionCount: int


class MessageDTO(BaseModel):
    id: int
    type: str  # "user" | "assistant"
    content: str
    createdAt: datetime


class SessionDetailDTO(BaseModel):
    id: int
    title: str
    knowledgeBases: list[KnowledgeBaseItemDTO]
    messages: list[MessageDTO]
    createdAt: datetime
    updatedAt: datetime
