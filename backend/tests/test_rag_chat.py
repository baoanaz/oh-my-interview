from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_rag_chat_session_service
from app.core.config import Settings, get_settings
from app.core.errors import BusinessError
from app.db.base import Base
from app.db.session import build_session_factory, session_scope
from app.main import create_app
from app.models.knowledge_base import KnowledgeBaseEntity
from app.models.rag_chat import RagChatMessageEntity, RagChatSessionEntity
from app.repositories.knowledge_base_repository import KnowledgeBaseRepository
from app.repositories.knowledge_base_vector_repository import VectorSearchResult
from app.repositories.rag_chat_repository import (
    RagChatMessageRepository,
    RagChatSessionRepository,
)
from app.schemas.rag_chat import (
    CreateSessionRequest,
    SendMessageRequest,
    UpdateKnowledgeBasesRequest,
    UpdateTitleRequest,
)
from app.services.knowledge_base_query_service import KnowledgeBaseQueryService
from app.services.llm_provider_service import ProviderRuntimeConfig
from app.services.rag_chat_session_service import RagChatSessionService


def make_knowledge_base(
    kb_id: int,
    *,
    name: str,
    category: str | None = None,
) -> KnowledgeBaseEntity:
    base_time = datetime(2026, 1, 1, 8, 0, 0)
    return KnowledgeBaseEntity(
        id=kb_id,
        file_hash=f"{kb_id:064x}",
        name=name,
        category=category,
        original_filename=f"{name.lower()}.txt",
        file_size=100 * kb_id,
        content_type="text/plain",
        storage_key=f"kb/{kb_id}.txt",
        storage_url=f"s3://bucket/kb/{kb_id}.txt",
        uploaded_at=base_time,
        last_accessed_at=base_time + timedelta(minutes=5),
        access_count=0,
        question_count=0,
        vector_status="COMPLETED",
        chunk_count=kb_id,
    )


@pytest.fixture
def db_session() -> Session:
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    with session_factory() as session:
        yield session
    Base.metadata.drop_all(engine)
    engine.dispose()


def seed_knowledge_bases(session: Session) -> None:
    repository = KnowledgeBaseRepository(session)
    repository.add(make_knowledge_base(1, name="Python Guide", category="Python"))
    repository.add(make_knowledge_base(2, name="Java Guide", category="Java"))
    session.commit()


class FakeChatClient:
    def __init__(self, response: str = "这是 RAG 回答") -> None:
        self.response = response
        self.calls: list = []

    def chat(self, runtime_config, system_prompt, user_prompt, max_tokens=None) -> str:
        self.calls.append((runtime_config, system_prompt, user_prompt))
        return self.response

    def stream_chat(self, runtime_config, system_prompt, user_prompt, max_tokens=None):
        self.calls.append((runtime_config, system_prompt, user_prompt))
        yield self.response


def embedding_runtime_config() -> ProviderRuntimeConfig:
    return ProviderRuntimeConfig(
        id="embedding",
        base_url="https://example.com",
        api_key="secret",
        model="chat-model",
        embedding_model="embedding-model",
        embedding_dimensions=2,
        supports_embedding=True,
        temperature=None,
    )


def build_service(session: Session, chat_response: str = "这是 RAG 回答") -> RagChatSessionService:
    session_repo = RagChatSessionRepository(session)
    message_repo = RagChatMessageRepository(session)
    kb_repo = KnowledgeBaseRepository(session)
    chat_client = FakeChatClient(chat_response)
    query_service = KnowledgeBaseQueryService(
        kb_repo,
        vector_search=lambda query, kb_ids, top_k, min_score: [
            VectorSearchResult(content="doc content", metadata={"kb_id": str(kb_ids[0])}, score=0.9)
        ],
        runtime_config_provider=embedding_runtime_config,
        chat_client=chat_client,
        settings=get_settings(),
    )
    return RagChatSessionService(session_repo, message_repo, kb_repo, query_service)


class TestRagChatSessionCRUD:
    """阶段 10：RAG Chat 会话 CRUD 测试。"""

    def test_create_session_with_title(self, db_session: Session) -> None:
        seed_knowledge_bases(db_session)
        service = build_service(db_session)

        dto = service.create_session(CreateSessionRequest(
            knowledgeBaseIds=[1, 2],
            title="自定义标题",
        ))
        db_session.commit()

        assert dto.id > 0
        assert dto.title == "自定义标题"
        assert dto.knowledgeBaseIds == [1, 2]
        assert dto.createdAt is not None

    def test_create_session_auto_generates_title(self, db_session: Session) -> None:
        seed_knowledge_bases(db_session)
        service = build_service(db_session)

        dto = service.create_session(CreateSessionRequest(knowledgeBaseIds=[1]))
        db_session.commit()

        assert dto.title == "Python Guide"

    def test_create_session_multiple_kbs_generates_count_title(self, db_session: Session) -> None:
        seed_knowledge_bases(db_session)
        service = build_service(db_session)

        dto = service.create_session(CreateSessionRequest(knowledgeBaseIds=[1, 2]))
        db_session.commit()

        assert dto.title == "2 个知识库对话"

    def test_create_session_fails_with_invalid_kb_ids(self, db_session: Session) -> None:
        seed_knowledge_bases(db_session)
        service = build_service(db_session)

        with pytest.raises(BusinessError) as exc_info:
            service.create_session(CreateSessionRequest(knowledgeBaseIds=[999]))

        assert exc_info.value.code == 404

    def test_list_sessions_ordered_by_pinned_and_updated(self, db_session: Session) -> None:
        seed_knowledge_bases(db_session)
        service = build_service(db_session)

        dto1 = service.create_session(CreateSessionRequest(knowledgeBaseIds=[1], title="A"))
        dto2 = service.create_session(CreateSessionRequest(knowledgeBaseIds=[2], title="B"))
        db_session.commit()

        service.toggle_pin(dto1.id)
        db_session.commit()

        items = service.list_sessions()
        assert len(items) == 2
        assert items[0].id == dto1.id
        assert items[0].isPinned is True
        assert items[1].id == dto2.id
        assert items[1].isPinned is False

    def test_get_session_detail_with_messages(self, db_session: Session) -> None:
        seed_knowledge_bases(db_session)
        service = build_service(db_session)

        dto = service.create_session(CreateSessionRequest(knowledgeBaseIds=[1], title="测试会话"))
        db_session.commit()

        # 手动添加消息
        msg_repo = RagChatMessageRepository(db_session)
        msg_repo.create(dto.id, "user", "你好", 0, completed=True)
        msg_repo.create(dto.id, "assistant", "你好！有什么可以帮你的？", 1, completed=True)
        db_session.commit()

        detail = service.get_session_detail(dto.id)

        assert detail.id == dto.id
        assert detail.title == "测试会话"
        assert len(detail.knowledgeBases) == 1
        assert detail.knowledgeBases[0].name == "Python Guide"
        assert len(detail.messages) == 2
        assert detail.messages[0].type == "user"
        assert detail.messages[0].content == "你好"
        assert detail.messages[1].type == "assistant"

    def test_update_session_title(self, db_session: Session) -> None:
        seed_knowledge_bases(db_session)
        service = build_service(db_session)

        dto = service.create_session(CreateSessionRequest(knowledgeBaseIds=[1]))
        db_session.commit()

        service.update_session_title(dto.id, "新标题")
        db_session.commit()

        detail = service.get_session_detail(dto.id)
        assert detail.title == "新标题"

    def test_toggle_pin(self, db_session: Session) -> None:
        seed_knowledge_bases(db_session)
        service = build_service(db_session)

        dto = service.create_session(CreateSessionRequest(knowledgeBaseIds=[1]))
        db_session.commit()

        service.toggle_pin(dto.id)
        db_session.commit()

        items = service.list_sessions()
        assert items[0].isPinned is True

        service.toggle_pin(dto.id)
        db_session.commit()

        items = service.list_sessions()
        assert items[0].isPinned is False

    def test_update_session_knowledge_bases(self, db_session: Session) -> None:
        seed_knowledge_bases(db_session)
        service = build_service(db_session)

        dto = service.create_session(CreateSessionRequest(knowledgeBaseIds=[1]))
        db_session.commit()

        service.update_session_knowledge_bases(dto.id, [1, 2])
        db_session.commit()

        detail = service.get_session_detail(dto.id)
        assert len(detail.knowledgeBases) == 2

    def test_delete_session(self, db_session: Session) -> None:
        seed_knowledge_bases(db_session)
        service = build_service(db_session)

        dto = service.create_session(CreateSessionRequest(knowledgeBaseIds=[1]))
        db_session.commit()

        service.delete_session(dto.id)
        db_session.commit()

        with pytest.raises(BusinessError) as exc_info:
            service.get_session_detail(dto.id)
        assert exc_info.value.code == 404


class TestRagChatStreamMessage:
    """阶段 10：RAG Chat 流式消息测试。"""

    def test_send_message_stream_creates_user_and_assistant_messages(
        self, db_session: Session
    ) -> None:
        seed_knowledge_bases(db_session)
        service = build_service(db_session, chat_response="这是流式回答")

        dto = service.create_session(CreateSessionRequest(knowledgeBaseIds=[1]))
        db_session.commit()

        chunks = list(service.send_message_stream(dto.id, "测试问题"))
        db_session.commit()

        assert any("这是流式回答" in chunk for chunk in chunks)
        assert chunks[-1] == "[DONE]"

        detail = service.get_session_detail(dto.id)
        assert len(detail.messages) == 2
        assert detail.messages[0].type == "user"
        assert detail.messages[0].content == "测试问题"
        assert detail.messages[1].type == "assistant"
        assert "这是流式回答" in detail.messages[1].content

    def test_send_message_stream_fails_without_knowledge_bases(
        self, db_session: Session
    ) -> None:
        seed_knowledge_bases(db_session)
        service = build_service(db_session)

        # 手动创建一个没有知识库的会话
        session_repo = RagChatSessionRepository(db_session)
        entity = session_repo.create("空会话", [])
        db_session.commit()

        with pytest.raises(BusinessError) as exc_info:
            list(service.send_message_stream(entity.id, "问题"))

        assert exc_info.value.code == 400

    def test_send_message_stream_loads_history_context(self, db_session: Session) -> None:
        seed_knowledge_bases(db_session)
        service = build_service(db_session, chat_response="回答")

        dto = service.create_session(CreateSessionRequest(knowledgeBaseIds=[1]))
        db_session.commit()

        # 第一轮对话
        list(service.send_message_stream(dto.id, "第一个问题"))
        db_session.commit()

        # 第二轮对话（应该加载历史）
        chunks = list(service.send_message_stream(dto.id, "第二个问题"))
        db_session.commit()

        assert chunks[-1] == "[DONE]"

        detail = service.get_session_detail(dto.id)
        assert len(detail.messages) == 4


def build_sqlite_session_factory() -> tuple[sessionmaker[Session], object]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return build_session_factory(engine), engine


class TestRagChatRouter:
    """阶段 10：RAG Chat Router 集成测试。"""

    def test_rag_chat_router_crud(self) -> None:
        session_factory, engine = build_sqlite_session_factory()
        with session_factory() as session:
            seed_knowledge_bases(session)

        def override_service():
            with session_scope(session_factory) as session:
                yield build_service(session)

        app = create_app()
        app.dependency_overrides[get_rag_chat_session_service] = override_service
        client = TestClient(app)

        # 创建会话
        create_resp = client.post("/api/rag-chat/sessions", json={
            "knowledgeBaseIds": [1],
            "title": "测试会话",
        })
        assert create_resp.status_code == 200
        assert create_resp.json()["code"] == 200
        session_id = create_resp.json()["data"]["id"]

        # 获取列表
        list_resp = client.get("/api/rag-chat/sessions")
        assert list_resp.json()["code"] == 200
        assert len(list_resp.json()["data"]) == 1

        # 获取详情
        detail_resp = client.get(f"/api/rag-chat/sessions/{session_id}")
        assert detail_resp.json()["code"] == 200
        assert detail_resp.json()["data"]["title"] == "测试会话"

        # 更新标题
        title_resp = client.put(f"/api/rag-chat/sessions/{session_id}/title", json={
            "title": "新标题",
        })
        assert title_resp.json()["code"] == 200

        # 置顶
        pin_resp = client.put(f"/api/rag-chat/sessions/{session_id}/pin")
        assert pin_resp.json()["code"] == 200

        # 更新知识库
        kb_resp = client.put(f"/api/rag-chat/sessions/{session_id}/knowledge-bases", json={
            "knowledgeBaseIds": [1, 2],
        })
        assert kb_resp.json()["code"] == 200

        # 删除
        delete_resp = client.delete(f"/api/rag-chat/sessions/{session_id}")
        assert delete_resp.json()["code"] == 200

        app.dependency_overrides.clear()
        engine.dispose()

    def test_rag_chat_router_stream_message(self) -> None:
        session_factory, engine = build_sqlite_session_factory()
        with session_factory() as session:
            seed_knowledge_bases(session)

        def override_service():
            with session_scope(session_factory) as session:
                yield build_service(session, chat_response="流式测试回答")

        app = create_app()
        app.dependency_overrides[get_rag_chat_session_service] = override_service
        client = TestClient(app)

        # 创建会话
        create_resp = client.post("/api/rag-chat/sessions", json={
            "knowledgeBaseIds": [1],
        })
        session_id = create_resp.json()["data"]["id"]

        # 流式消息
        stream_resp = client.post(
            f"/api/rag-chat/sessions/{session_id}/messages/stream",
            json={"question": "测试问题"},
        )
        assert stream_resp.status_code == 200
        assert stream_resp.headers["content-type"].startswith("text/event-stream")
        assert "流式测试回答" in stream_resp.text

        app.dependency_overrides.clear()
        engine.dispose()
