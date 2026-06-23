import logging
from collections.abc import Iterator

from app.core.errors import BusinessError, ErrorCode
from app.models.knowledge_base import KnowledgeBaseEntity
from app.models.rag_chat import RagChatMessageEntity, RagChatSessionEntity
from app.repositories.knowledge_base_repository import KnowledgeBaseRepository
from app.repositories.rag_chat_repository import (
    RagChatMessageRepository,
    RagChatSessionRepository,
)
from app.schemas.knowledge_base import QueryRequest
from app.schemas.rag_chat import (
    CreateSessionRequest,
    KnowledgeBaseItemDTO,
    MessageDTO,
    SessionDTO,
    SessionDetailDTO,
    SessionListItemDTO,
)
from app.services.knowledge_base_query_service import KnowledgeBaseQueryService

logger = logging.getLogger(__name__)


class RagChatSessionService:
    def __init__(
        self,
        session_repository: RagChatSessionRepository,
        message_repository: RagChatMessageRepository,
        kb_repository: KnowledgeBaseRepository,
        query_service: KnowledgeBaseQueryService,
    ) -> None:
        self.session_repository = session_repository
        self.message_repository = message_repository
        self.kb_repository = kb_repository
        self.query_service = query_service

    def create_session(self, request: CreateSessionRequest) -> SessionDTO:
        kb_entities = self.kb_repository.list_by_ids(request.knowledgeBaseIds)
        if len(kb_entities) != len(request.knowledgeBaseIds):
            raise BusinessError(ErrorCode.NOT_FOUND, "部分知识库不存在")

        title = request.title.strip() if request.title and request.title.strip() else self._generate_title(kb_entities)

        entity = self.session_repository.create(title, request.knowledgeBaseIds)
        return self._to_session_dto(entity)

    def list_sessions(self) -> list[SessionListItemDTO]:
        entities = self.session_repository.list_all()
        return [self._to_session_list_item(entity) for entity in entities]

    def get_session_detail(self, session_id: int) -> SessionDetailDTO:
        entity = self.session_repository.get_with_messages(session_id)
        if entity is None:
            raise BusinessError(ErrorCode.NOT_FOUND, "会话不存在")

        messages = self.message_repository.list_by_session(session_id)
        return self._to_session_detail(entity, messages)

    def update_session_title(self, session_id: int, title: str) -> None:
        entity = self.session_repository.update_title(session_id, title)
        if entity is None:
            raise BusinessError(ErrorCode.NOT_FOUND, "会话不存在")

    def toggle_pin(self, session_id: int) -> None:
        entity = self.session_repository.toggle_pin(session_id)
        if entity is None:
            raise BusinessError(ErrorCode.NOT_FOUND, "会话不存在")

    def update_session_knowledge_bases(self, session_id: int, knowledge_base_ids: list[int]) -> None:
        kb_entities = self.kb_repository.list_by_ids(knowledge_base_ids)
        if len(kb_entities) != len(knowledge_base_ids):
            raise BusinessError(ErrorCode.NOT_FOUND, "部分知识库不存在")

        entity = self.session_repository.update_knowledge_bases(session_id, knowledge_base_ids)
        if entity is None:
            raise BusinessError(ErrorCode.NOT_FOUND, "会话不存在")

    def delete_session(self, session_id: int) -> None:
        if not self.session_repository.delete(session_id):
            raise BusinessError(ErrorCode.NOT_FOUND, "会话不存在")

    def send_message_stream(self, session_id: int, question: str) -> Iterator[str]:
        """准备消息（保存用户消息，创建 AI 占位），然后返回流式回答。"""
        entity = self.session_repository.get(session_id)
        if entity is None:
            raise BusinessError(ErrorCode.NOT_FOUND, "会话不存在")

        kb_ids = entity.get_knowledge_base_ids()
        if not kb_ids:
            raise BusinessError(ErrorCode.BAD_REQUEST, "会话未关联知识库")

        next_order = entity.message_count

        # 保存用户消息
        user_msg = self.message_repository.create(
            session_id=session_id,
            message_type="user",
            content=question,
            message_order=next_order,
            completed=True,
        )

        # 创建 AI 消息占位
        ai_msg = self.message_repository.create(
            session_id=session_id,
            message_type="assistant",
            content="",
            message_order=next_order + 1,
            completed=False,
        )

        # 更新会话消息数量
        self.session_repository.increment_message_count(session_id, delta=2)

        logger.info("准备流式消息: sessionId=%d, messageId=%d", session_id, ai_msg.id)

        # 加载历史上下文（排除当前轮的 user 消息）
        history = self._load_history_messages(session_id)

        # 构建 query context
        query_request = QueryRequest(knowledgeBaseIds=kb_ids, question=question)
        query_context = self.query_service.build_query_context(
            kb_ids, question, [self._message_to_history_string(m) for m in history]
        )

        full_content = ""
        try:
            for chunk in self.query_service._stream_with_context(query_context):
                if chunk == "[DONE]":
                    yield "[DONE]"
                    break
                full_content += chunk
                yield chunk
        except Exception as exc:
            logger.error("RAG 聊天流式错误: sessionId=%d, error=%s", session_id, exc, exc_info=True)
            error_msg = f"【错误】回答生成失败：{exc}"
            full_content = full_content or error_msg
            yield error_msg
            yield "[DONE]"
        finally:
            # 完成后更新 AI 消息内容
            self.message_repository.complete(ai_msg.id, full_content)
            logger.info("完成流式消息: messageId=%d, contentLength=%d", ai_msg.id, len(full_content))

    def _load_history_messages(self, session_id: int) -> list[RagChatMessageEntity]:
        """加载会话中最近的历史消息作为多轮上下文，排除当前轮的 user 消息。"""
        limit = self.query_service.settings.rag_history_max_messages + 1
        recent = self.message_repository.list_recent_completed(session_id, limit)

        if len(recent) <= 1:
            return []

        # 查询结果按 messageOrder DESC 排列，最后一条是当前轮的 user 消息，排除
        history = recent[1:]
        history.reverse()  # 反转为正序
        return history

    @staticmethod
    def _message_to_history_string(msg: RagChatMessageEntity) -> str:
        """将消息实体转换为历史上下文字符串格式。"""
        role = "user" if msg.type == "user" else "assistant"
        import json
        return json.dumps({"role": role, "content": msg.content}, ensure_ascii=False)

    @staticmethod
    def _generate_title(kb_entities: list[KnowledgeBaseEntity]) -> str:
        if not kb_entities:
            return "新对话"
        if len(kb_entities) == 1:
            return kb_entities[0].name
        return f"{len(kb_entities)} 个知识库对话"

    @staticmethod
    def _to_session_dto(entity: RagChatSessionEntity) -> SessionDTO:
        return SessionDTO(
            id=entity.id,
            title=entity.title,
            knowledgeBaseIds=entity.get_knowledge_base_ids(),
            createdAt=entity.created_at,
        )

    @staticmethod
    def _to_session_list_item(entity: RagChatSessionEntity) -> SessionListItemDTO:
        kb_names = [kb.name for kb in entity.knowledge_bases]
        return SessionListItemDTO(
            id=entity.id,
            title=entity.title,
            messageCount=entity.message_count,
            knowledgeBaseNames=kb_names,
            updatedAt=entity.updated_at,
            isPinned=entity.is_pinned or False,
        )

    @staticmethod
    def _to_session_detail(
        entity: RagChatSessionEntity,
        messages: list[RagChatMessageEntity],
    ) -> SessionDetailDTO:
        kb_dtos = [
            KnowledgeBaseItemDTO(
                id=kb.id,
                name=kb.name,
                originalFilename=kb.original_filename,
                fileSize=kb.file_size,
                contentType=kb.content_type,
                uploadedAt=kb.uploaded_at,
                lastAccessedAt=kb.last_accessed_at,
                accessCount=kb.access_count,
                questionCount=kb.question_count,
            )
            for kb in entity.knowledge_bases
        ]
        msg_dtos = [
            MessageDTO(
                id=msg.id,
                type=msg.type,
                content=msg.content,
                createdAt=msg.created_at,
            )
            for msg in messages
        ]
        return SessionDetailDTO(
            id=entity.id,
            title=entity.title,
            knowledgeBases=kb_dtos,
            messages=msg_dtos,
            createdAt=entity.created_at,
            updatedAt=entity.updated_at,
        )
