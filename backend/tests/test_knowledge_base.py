from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_knowledge_base_service
from app.core.config import get_settings
from app.core.errors import BusinessError
from app.db.base import Base
from app.db.session import build_session_factory, session_scope
from app.infrastructure.file_services import DocumentParseService, LocalFileStorageService
from app.main import create_app
from app.models.knowledge_base import KnowledgeBaseEntity
from app.repositories.knowledge_base_repository import KnowledgeBaseRepository
from app.repositories.knowledge_base_vector_repository import (
    KnowledgeBaseVectorRepository,
    VectorSearchResult,
)
from app.schemas.knowledge_base import QueryRequest, UpdateCategoryRequest
from app.services.knowledge_base_query_service import (
    NO_RESULT_RESPONSE,
    KnowledgeBaseQueryService,
)
from app.services.knowledge_base_service import KnowledgeBaseService
from app.services.knowledge_base_vector_service import (
    KnowledgeBaseVectorService,
    TextChunkingService,
)
from app.services.llm_provider_service import ProviderRuntimeConfig


def make_knowledge_base(
    knowledge_base_id: int,
    *,
    name: str,
    category: str | None,
    original_filename: str,
    file_size: int,
    access_count: int,
    question_count: int,
    vector_status: str,
    uploaded_at: datetime,
) -> KnowledgeBaseEntity:
    return KnowledgeBaseEntity(
        id=knowledge_base_id,
        file_hash=f"{knowledge_base_id:064x}",
        name=name,
        category=category,
        original_filename=original_filename,
        file_size=file_size,
        content_type="text/plain",
        storage_key=f"kb/{knowledge_base_id}.txt",
        storage_url=f"s3://bucket/kb/{knowledge_base_id}.txt",
        uploaded_at=uploaded_at,
        last_accessed_at=uploaded_at + timedelta(minutes=5),
        access_count=access_count,
        question_count=question_count,
        vector_status=vector_status,
        chunk_count=knowledge_base_id,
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
    base_time = datetime(2026, 1, 1, 8, 0, 0)
    repository.add(
        make_knowledge_base(
            1,
            name="Python Guide",
            category="Python",
            original_filename="python.txt",
            file_size=100,
            access_count=5,
            question_count=2,
            vector_status="COMPLETED",
            uploaded_at=base_time,
        )
    )
    repository.add(
        make_knowledge_base(
            2,
            name="Java Guide",
            category="Java",
            original_filename="java.txt",
            file_size=300,
            access_count=1,
            question_count=7,
            vector_status="PROCESSING",
            uploaded_at=base_time + timedelta(hours=1),
        )
    )
    repository.add(
        make_knowledge_base(
            3,
            name="Operations Note",
            category=None,
            original_filename="ops.md",
            file_size=200,
            access_count=9,
            question_count=0,
            vector_status="FAILED",
            uploaded_at=base_time + timedelta(hours=2),
        )
    )
    session.commit()


class FakeEmbeddingClient:
    def __init__(self) -> None:
        self.requests: list[list[str]] = []

    def embed_documents(
        self,
        runtime_config: ProviderRuntimeConfig,
        texts: list[str],
    ) -> list[list[float]]:
        self.requests.append(texts)
        return [
            [float(len(text)), float(index + 1)]
            for index, text in enumerate(texts)
        ]


class FailingEmbeddingClient:
    def embed_documents(
        self,
        runtime_config: ProviderRuntimeConfig,
        texts: list[str],
    ) -> list[list[float]]:
        raise BusinessError(7001, "embedding api unavailable")


class FakeChatClient:
    def __init__(self, response: str = "这是知识库回答") -> None:
        self.response = response
        self.calls: list[tuple[ProviderRuntimeConfig, str, str]] = []

    def chat(
        self,
        runtime_config: ProviderRuntimeConfig,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int | None = None,
    ) -> str:
        self.calls.append((runtime_config, system_prompt, user_prompt))
        return self.response

    def stream_chat(
        self,
        runtime_config: ProviderRuntimeConfig,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int | None = None,
    ):
        self.calls.append((runtime_config, system_prompt, user_prompt))
        yield self.response


class RewriteChatClient:
    """Returns different responses based on whether the call is a rewrite or answer."""

    def __init__(self, rewrite_response: str, answer_response: str) -> None:
        self.rewrite_response = rewrite_response
        self.answer_response = answer_response
        self.calls: list[tuple[ProviderRuntimeConfig, str, str]] = []

    def chat(
        self,
        runtime_config: ProviderRuntimeConfig,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int | None = None,
    ) -> str:
        self.calls.append((runtime_config, system_prompt, user_prompt))
        if "检索查询改写" in system_prompt or "改写" in user_prompt:
            return self.rewrite_response
        return self.answer_response

    def stream_chat(
        self,
        runtime_config: ProviderRuntimeConfig,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int | None = None,
    ):
        self.calls.append((runtime_config, system_prompt, user_prompt))
        yield self.answer_response


class FailingStreamChatClient:
    """Chat client that succeeds for rewrite but fails during stream."""

    def __init__(self, rewrite_response: str = "改写的查询") -> None:
        self.rewrite_response = rewrite_response
        self.calls: list[tuple[ProviderRuntimeConfig, str, str]] = []

    def chat(
        self,
        runtime_config: ProviderRuntimeConfig,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int | None = None,
    ) -> str:
        self.calls.append((runtime_config, system_prompt, user_prompt))
        return self.rewrite_response

    def stream_chat(
        self,
        runtime_config: ProviderRuntimeConfig,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int | None = None,
    ):
        self.calls.append((runtime_config, system_prompt, user_prompt))
        raise RuntimeError("AI 服务暂时不可用")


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


def test_knowledge_base_model_metadata_matches_java_entity_contract() -> None:
    table = KnowledgeBaseEntity.__table__

    assert table.name == "knowledge_bases"
    assert table.c.id.primary_key is True
    assert table.c.file_hash.nullable is False
    assert table.c.file_hash.type.length == 64
    assert table.c.name.nullable is False
    assert table.c.category.type.length == 100
    assert table.c.original_filename.nullable is False
    assert table.c.storage_key.type.length == 500
    assert table.c.storage_url.type.length == 1000
    assert table.c.vector_status.type.length == 20
    assert table.c.vector_error.type.length == 500


def test_knowledge_base_repository_lists_filters_searches_and_counts(db_session: Session) -> None:
    seed_knowledge_bases(db_session)
    repository = KnowledgeBaseRepository(db_session)

    assert [item.id for item in repository.list_all()] == [3, 2, 1]
    assert [item.id for item in repository.list_all(sort_by="size")] == [2, 3, 1]
    assert [item.id for item in repository.list_all(vector_status="COMPLETED")] == [1]
    assert repository.list_categories() == ["Java", "Python"]
    assert [item.id for item in repository.list_by_category(None)] == [3]
    assert [item.id for item in repository.search("guide")] == [2, 1]
    assert repository.count() == 3
    assert repository.sum_question_count() == 9
    assert repository.sum_access_count() == 15
    assert repository.count_by_vector_status("PROCESSING") == 1


def test_knowledge_base_query_service_returns_answer_and_updates_question_count(
    db_session: Session,
) -> None:
    seed_knowledge_bases(db_session)
    repository = KnowledgeBaseRepository(db_session)
    search_calls: list[tuple[str, list[int], int, float]] = []
    chat_client = RewriteChatClient(
        rewrite_response="FastAPI 怎么做后端开发",
        answer_response="## 回答\n\n- 使用 FastAPI\n- 使用 SQLAlchemy",
    )
    query_service = KnowledgeBaseQueryService(
        repository,
        vector_search=lambda query, knowledge_base_ids, top_k, min_score: (
            search_calls.append((query, list(knowledge_base_ids), top_k, min_score))
            or [
                VectorSearchResult(
                    content="FastAPI 适合构建 Python 后端服务。",
                    metadata={"kb_id": "1"},
                    score=0.91,
                ),
                VectorSearchResult(
                    content="SQLAlchemy 负责数据库访问。",
                    metadata={"kb_id": "2"},
                    score=0.84,
                ),
            ]
        ),
        runtime_config_provider=embedding_runtime_config,
        chat_client=chat_client,
        settings=get_settings(),
    )

    response = query_service.query_knowledge_base(
        QueryRequest(knowledgeBaseIds=[1, 2], question="FastAPI 怎么做后端开发")
    )
    db_session.commit()

    assert response.knowledgeBaseId == 1
    assert response.knowledgeBaseName == "Python Guide、Java Guide"
    assert "FastAPI" in response.answer
    assert search_calls == [("FastAPI 怎么做后端开发", [1, 2], 8, 0.28)]
    assert repository.get(1).question_count == 3
    assert repository.get(2).question_count == 8
    assert len(chat_client.calls) == 2
    assert "FastAPI 适合构建 Python 后端服务。" in chat_client.calls[1][2]


def test_knowledge_base_query_service_returns_no_result_message_when_search_misses(
    db_session: Session,
) -> None:
    seed_knowledge_bases(db_session)
    repository = KnowledgeBaseRepository(db_session)
    query_service = KnowledgeBaseQueryService(
        repository,
        vector_search=lambda query, knowledge_base_ids, top_k, min_score: [],
        runtime_config_provider=embedding_runtime_config,
        chat_client=FakeChatClient(),
        settings=get_settings(),
    )

    response = query_service.query_knowledge_base(
        QueryRequest(knowledgeBaseIds=[1], question="API")
    )
    db_session.commit()

    assert response.answer == NO_RESULT_RESPONSE
    assert response.knowledgeBaseName == "Python Guide"
    assert repository.get(1).question_count == 3


def test_knowledge_base_service_updates_deletes_and_defers_unmigrated_work(
    db_session: Session,
    tmp_path,
) -> None:
    seed_knowledge_bases(db_session)
    service = KnowledgeBaseService(
        KnowledgeBaseRepository(db_session),
        storage_service=LocalFileStorageService(tmp_path / "kb-storage"),
    )

    service.update_category(1, UpdateCategoryRequest(category="  Backend  "))
    assert KnowledgeBaseRepository(db_session).get(1).category == "Backend"
    service.update_category(1, UpdateCategoryRequest(category=" "))
    assert KnowledgeBaseRepository(db_session).get(1).category is None

    with pytest.raises(BusinessError) as invalid_status:
        service.list_knowledge_bases(vector_status="bad")
    assert invalid_status.value.code == 400

    with pytest.raises(BusinessError) as query_error:
        service.query_knowledge_base(QueryRequest(knowledgeBaseIds=[1], question="如何准备面试？"))
    assert query_error.value.code == 6004

    with pytest.raises(BusinessError) as vectorize_error:
        service.revectorize(1)
    assert vectorize_error.value.code == 6006

    service.delete_knowledge_base(3)
    db_session.flush()
    assert KnowledgeBaseRepository(db_session).get(3) is None

    with pytest.raises(BusinessError) as not_found:
        service.get_knowledge_base(999)
    assert not_found.value.code == 6001


def test_knowledge_base_upload_stores_file_parses_text_and_handles_duplicates(
    db_session: Session,
    tmp_path,
) -> None:
    storage_service = LocalFileStorageService(tmp_path / "kb-storage")
    service = KnowledgeBaseService(
        KnowledgeBaseRepository(db_session),
        storage_service=storage_service,
    )
    content = "Python 面试知识点\nFastAPI 和 SQLAlchemy".encode()

    result = service.upload_knowledge_base(
        filename="python.md",
        content_type="text/markdown",
        content=content,
        name="Python 手册",
        category="Backend",
    )
    db_session.commit()

    assert result["duplicate"] is False
    assert result["knowledgeBase"]["name"] == "Python 手册"
    assert result["knowledgeBase"]["category"] == "Backend"
    assert result["knowledgeBase"]["contentLength"] > 0
    assert result["knowledgeBase"]["vectorStatus"] == "PENDING"
    file_key = result["storage"]["fileKey"]
    assert storage_service.download_file(file_key) == content

    duplicate = service.upload_knowledge_base(
        filename="copy.md",
        content_type="text/markdown",
        content=content,
    )
    db_session.commit()

    assert duplicate["duplicate"] is True
    assert duplicate["knowledgeBase"]["id"] == result["knowledgeBase"]["id"]
    assert duplicate["knowledgeBase"]["contentLength"] == 0
    assert KnowledgeBaseRepository(db_session).get(result["knowledgeBase"]["id"]).access_count == 2

    downloaded = service.download_knowledge_base(result["knowledgeBase"]["id"])
    assert downloaded.filename == "python.md"
    assert downloaded.content_type == "text/markdown"
    assert downloaded.content == content


def test_document_parser_reads_docx_text() -> None:
    from docx import Document
    from io import BytesIO

    document = Document()
    document.add_paragraph("第一段")
    document.add_paragraph("第二段")
    buffer = BytesIO()
    document.save(buffer)

    content = DocumentParseService().parse_content(
        content=buffer.getvalue(),
        filename="guide.docx",
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )

    assert "第一段" in content
    assert "第二段" in content


def test_knowledge_base_revectorize_splits_embeds_and_promotes_vectors(
    db_session: Session,
    tmp_path,
) -> None:
    storage_service = LocalFileStorageService(tmp_path / "kb-storage")
    vector_repository = KnowledgeBaseVectorRepository(db_session)
    embedding_client = FakeEmbeddingClient()
    vector_service = KnowledgeBaseVectorService(
        vector_repository,
        embedding_client=embedding_client,
        runtime_config_provider=embedding_runtime_config,
        text_chunking_service=TextChunkingService(max_chunk_chars=28),
        batch_size=2,
    )
    service = KnowledgeBaseService(
        KnowledgeBaseRepository(db_session),
        storage_service=storage_service,
        vectorization_service=vector_service,
    )
    content = (
        "FastAPI chunk one. "
        "SQLAlchemy chunk two. "
        "Vector search chunk three."
    ).encode()
    upload_result = service.upload_knowledge_base(
        filename="vector.txt",
        content_type="text/plain",
        content=content,
    )
    db_session.commit()

    uploaded_id = upload_result["knowledgeBase"]["id"]
    service.revectorize(uploaded_id)
    db_session.commit()

    entity = KnowledgeBaseRepository(db_session).get(uploaded_id)
    vector_entries = vector_repository.list_by_knowledge_base_id(uploaded_id)
    assert entity.vector_status == "COMPLETED"
    assert entity.vector_error is None
    assert entity.chunk_count == len(vector_entries)
    assert entity.chunk_count >= 2
    assert sum(len(request) for request in embedding_client.requests) == entity.chunk_count
    assert all(entry.document_metadata["kb_id"] == str(uploaded_id) for entry in vector_entries)
    assert all("kb_vector_job_id" not in entry.document_metadata for entry in vector_entries)


def test_knowledge_base_revectorize_marks_failed_when_embedding_fails(
    db_session: Session,
    tmp_path,
) -> None:
    storage_service = LocalFileStorageService(tmp_path / "kb-storage")
    vector_service = KnowledgeBaseVectorService(
        KnowledgeBaseVectorRepository(db_session),
        embedding_client=FailingEmbeddingClient(),
        runtime_config_provider=embedding_runtime_config,
    )
    service = KnowledgeBaseService(
        KnowledgeBaseRepository(db_session),
        storage_service=storage_service,
        vectorization_service=vector_service,
    )
    upload_result = service.upload_knowledge_base(
        filename="vector.txt",
        content_type="text/plain",
        content=b"content for failed vectorization",
    )
    db_session.commit()

    uploaded_id = upload_result["knowledgeBase"]["id"]
    service.revectorize(uploaded_id)
    db_session.commit()

    entity = KnowledgeBaseRepository(db_session).get(uploaded_id)
    assert entity.vector_status == "FAILED"
    assert entity.chunk_count == 0
    assert "embedding api unavailable" in entity.vector_error


def build_sqlite_session_factory() -> tuple[sessionmaker[Session], object]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return build_session_factory(engine), engine


def test_knowledge_base_router_uses_repository_dependency(tmp_path) -> None:
    session_factory, engine = build_sqlite_session_factory()
    with session_factory() as session:
        seed_knowledge_bases(session)

    chat_client = FakeChatClient("知识库命中回答")

    def override_knowledge_base_service():
        with session_scope(session_factory) as session:
            repository = KnowledgeBaseRepository(session)
            yield KnowledgeBaseService(
                repository,
                storage_service=LocalFileStorageService(tmp_path / "kb-storage"),
                query_service=KnowledgeBaseQueryService(
                    repository,
                    vector_search=lambda query, knowledge_base_ids, top_k, min_score: [
                        VectorSearchResult(
                            content="FastAPI knowledge base",
                            metadata={"kb_id": str(knowledge_base_ids[0])},
                            score=0.9,
                        )
                    ],
                    runtime_config_provider=embedding_runtime_config,
                    chat_client=chat_client,
                    settings=get_settings(),
                ),
            )

    app = create_app()
    app.dependency_overrides[get_knowledge_base_service] = override_knowledge_base_service
    client = TestClient(app)

    list_response = client.get("/api/knowledgebase/list?sortBy=access")
    assert list_response.status_code == 200
    assert list_response.json()["code"] == 200
    assert [item["id"] for item in list_response.json()["data"]] == [3, 1, 2]

    stats_response = client.get("/api/knowledgebase/stats")
    assert stats_response.json()["data"] == {
        "totalCount": 3,
        "totalQuestionCount": 9,
        "totalAccessCount": 15,
        "completedCount": 1,
        "processingCount": 1,
    }

    category_response = client.put("/api/knowledgebase/2/category", json={"category": "Backend"})
    assert category_response.json()["code"] == 200
    assert client.get("/api/knowledgebase/category/Backend").json()["data"][0]["id"] == 2

    upload_response = client.post(
        "/api/knowledgebase/upload",
        files={"file": ("upload.txt", b"FastAPI knowledge base", "text/plain")},
        data={"name": "Upload Test", "category": "Backend"},
    )
    assert upload_response.json()["code"] == 200
    upload_data = upload_response.json()["data"]
    assert upload_data["duplicate"] is False
    assert upload_data["knowledgeBase"]["name"] == "Upload Test"
    uploaded_id = upload_data["knowledgeBase"]["id"]

    duplicate_response = client.post(
        "/api/knowledgebase/upload",
        files={"file": ("upload-copy.txt", b"FastAPI knowledge base", "text/plain")},
    )
    assert duplicate_response.json()["data"]["duplicate"] is True
    assert duplicate_response.json()["data"]["knowledgeBase"]["id"] == uploaded_id

    download_response = client.get(f"/api/knowledgebase/{uploaded_id}/download")
    assert download_response.status_code == 200
    assert download_response.content == b"FastAPI knowledge base"
    assert "filename=" in download_response.headers["content-disposition"]

    query_response = client.post(
        "/api/knowledgebase/query",
        json={"knowledgeBaseIds": [1], "question": "怎么准备？"},
    )
    assert query_response.json()["code"] == 200
    assert query_response.json()["data"] == {
        "answer": "知识库命中回答",
        "knowledgeBaseId": 1,
        "knowledgeBaseName": "Python Guide",
    }

    query_stream_response = client.post(
        "/api/knowledgebase/query/stream",
        json={"knowledgeBaseIds": [1], "question": "怎么准备？"},
    )
    assert query_stream_response.status_code == 200
    assert query_stream_response.headers["content-type"].startswith("text/event-stream")
    assert "知识库命中回答" in query_stream_response.text

    delete_response = client.delete("/api/knowledgebase/3")
    assert delete_response.json()["code"] == 200
    assert client.get("/api/knowledgebase/3").json()["code"] == 6001

    app.dependency_overrides.clear()
    engine.dispose()


class TestKnowledgeBaseQueryRewrite:
    """阶段 9 完善：query rewrite 和 history 格式化测试。"""

    def test_rewrite_executes_without_history_when_enabled(self, db_session: Session) -> None:
        """Java 行为：rewriteEnabled=true 时即使无 history 也调用 LLM 改写。"""
        seed_knowledge_bases(db_session)
        repository = KnowledgeBaseRepository(db_session)
        chat_client = RewriteChatClient(
            rewrite_response="改写的 FastAPI 后端开发查询",
            answer_response="## 回答\n\nFastAPI 相关内容",
        )
        search_calls: list[tuple[str, list[int], int, float]] = []
        query_service = KnowledgeBaseQueryService(
            repository,
            vector_search=lambda query, kb_ids, top_k, min_score: (
                search_calls.append((query, list(kb_ids), top_k, min_score))
                or [VectorSearchResult(content="doc", metadata={"kb_id": "1"}, score=0.9)]
            ),
            runtime_config_provider=embedding_runtime_config,
            chat_client=chat_client,
            settings=get_settings(),
        )

        response = query_service.query_knowledge_base(
            QueryRequest(knowledgeBaseIds=[1], question="FastAPI 怎么做后端开发")
        )

        assert len(chat_client.calls) == 2
        rewrite_call = chat_client.calls[0]
        assert "FastAPI" in rewrite_call[2]
        assert search_calls[0][0] == "改写的 FastAPI 后端开发查询"
        assert response.answer == "## 回答\n\nFastAPI 相关内容"

    def test_rewrite_skipped_when_disabled(self, db_session: Session) -> None:
        """rewriteEnabled=false 时不调用 LLM 改写，直接用原问题检索。"""
        from app.core.config import Settings

        seed_knowledge_bases(db_session)
        repository = KnowledgeBaseRepository(db_session)
        chat_client = FakeChatClient("回答内容")
        settings = Settings(rag_rewrite_enabled=False)
        search_calls: list[str] = []
        query_service = KnowledgeBaseQueryService(
            repository,
            vector_search=lambda query, kb_ids, top_k, min_score: (
                search_calls.append(query)
                or [VectorSearchResult(content="doc", metadata={"kb_id": "1"}, score=0.9)]
            ),
            runtime_config_provider=embedding_runtime_config,
            chat_client=chat_client,
            settings=settings,
        )

        query_service.query_knowledge_base(
            QueryRequest(knowledgeBaseIds=[1], question="FastAPI")
        )

        assert len(chat_client.calls) == 1
        assert search_calls[0] == "FastAPI"

    def test_rewrite_falls_back_to_original_on_error(self, db_session: Session) -> None:
        """改写失败时回退到原问题继续检索。"""
        seed_knowledge_bases(db_session)
        repository = KnowledgeBaseRepository(db_session)

        class FailingRewriteClient:
            def __init__(self) -> None:
                self.calls: list[tuple] = []

            def chat(self, runtime_config, system_prompt, user_prompt, max_tokens=None):
                self.calls.append((runtime_config, system_prompt, user_prompt))
                if "改写" in user_prompt or "改写" in system_prompt:
                    raise RuntimeError("rewrite service unavailable")
                return "回答内容"

            def stream_chat(self, runtime_config, system_prompt, user_prompt, max_tokens=None):
                self.calls.append((runtime_config, system_prompt, user_prompt))
                yield "回答内容"

        client = FailingRewriteClient()
        search_calls: list[str] = []
        query_service = KnowledgeBaseQueryService(
            repository,
            vector_search=lambda query, kb_ids, top_k, min_score: (
                search_calls.append(query)
                or [VectorSearchResult(content="doc", metadata={"kb_id": "1"}, score=0.9)]
            ),
            runtime_config_provider=embedding_runtime_config,
            chat_client=client,
            settings=get_settings(),
        )

        query_service.query_knowledge_base(
            QueryRequest(knowledgeBaseIds=[1], question="FastAPI 开发")
        )

        assert search_calls[0] == "FastAPI 开发"


class TestHistoryFormatting:
    """阶段 9 完善：history 格式化带角色前缀。"""

    def test_format_history_with_role_prefixes(self) -> None:
        """Java 行为：用户消息前缀 '用户:'，助手消息前缀 '助手:'。"""
        service = KnowledgeBaseQueryService(
            repository=None,
            vector_search=lambda *args: [],
            runtime_config_provider=embedding_runtime_config,
            settings=get_settings(),
        )
        history = [
            '{"role":"user","content":"什么是 FastAPI？"}',
            '{"role":"assistant","content":"FastAPI 是一个现代 Python Web 框架"}',
            '{"role":"user","content":"它和 Flask 有什么区别？"}',
        ]
        formatted = service._format_history(history)

        assert "用户:" in formatted
        assert "助手:" in formatted

    def test_format_history_truncates_assistant_messages(self) -> None:
        """助手消息截断到 200 字符并追加 '...'。"""
        service = KnowledgeBaseQueryService(
            repository=None,
            vector_search=lambda *args: [],
            runtime_config_provider=embedding_runtime_config,
            settings=get_settings(),
        )
        long_answer = "A" * 300
        history = [
            f'{{"role":"assistant","content":"{long_answer}"}}',
        ]
        formatted = service._format_history(history)

        assert len(formatted) < 250
        assert "..." in formatted

    def test_format_history_respects_max_messages(self) -> None:
        """超过 max_messages 时只取最近的 N 条。"""
        service = KnowledgeBaseQueryService(
            repository=None,
            vector_search=lambda *args: [],
            runtime_config_provider=embedding_runtime_config,
            settings=get_settings(),
        )
        history = [f'{{"role":"user","content":"问题 {i}"}}' for i in range(20)]
        formatted = service._format_history(history)

        lines = [line for line in formatted.split("\n") if line.strip()]
        assert len(lines) <= service.settings.rag_history_max_messages


class TestStreamProtocol:
    """阶段 9 完善：SSE 事件协议、探测窗口归一化、错误降级。"""

    def test_stream_sends_done_marker(self, db_session: Session) -> None:
        """流式完成时发送 data: [DONE] 标记。"""
        seed_knowledge_bases(db_session)
        repository = KnowledgeBaseRepository(db_session)
        chat_client = FakeChatClient("正常回答内容")
        query_service = KnowledgeBaseQueryService(
            repository,
            vector_search=lambda query, kb_ids, top_k, min_score: [
                VectorSearchResult(content="doc", metadata={"kb_id": "1"}, score=0.9)
            ],
            runtime_config_provider=embedding_runtime_config,
            chat_client=chat_client,
            settings=get_settings(),
        )

        chunks = list(query_service.query_knowledge_base_stream(
            QueryRequest(knowledgeBaseIds=[1], question="测试问题")
        ))

        assert chunks[-1] == "[DONE]"

    def test_stream_normalizes_no_result_in_probe_window(self, db_session: Session) -> None:
        """探测窗口内识别'无信息'模式并归一化为固定模板。"""
        seed_knowledge_bases(db_session)
        repository = KnowledgeBaseRepository(db_session)
        chat_client = FakeChatClient("没有找到相关信息，请换个问题")
        query_service = KnowledgeBaseQueryService(
            repository,
            vector_search=lambda query, kb_ids, top_k, min_score: [
                VectorSearchResult(content="doc", metadata={"kb_id": "1"}, score=0.9)
            ],
            runtime_config_provider=embedding_runtime_config,
            chat_client=chat_client,
            settings=get_settings(),
        )

        chunks = list(query_service.query_knowledge_base_stream(
            QueryRequest(knowledgeBaseIds=[1], question="测试问题")
        ))

        assert chunks[0] == NO_RESULT_RESPONSE
        assert chunks[-1] == "[DONE]"

    def test_stream_handles_chat_error_gracefully(self, db_session: Session) -> None:
        """流式输出出错时降级输出错误消息而不是抛异常。"""
        seed_knowledge_bases(db_session)
        repository = KnowledgeBaseRepository(db_session)
        chat_client = FailingStreamChatClient()
        query_service = KnowledgeBaseQueryService(
            repository,
            vector_search=lambda query, kb_ids, top_k, min_score: [
                VectorSearchResult(content="doc", metadata={"kb_id": "1"}, score=0.9)
            ],
            runtime_config_provider=embedding_runtime_config,
            chat_client=chat_client,
            settings=get_settings(),
        )

        chunks = list(query_service.query_knowledge_base_stream(
            QueryRequest(knowledgeBaseIds=[1], question="测试问题")
        ))

        assert any("错误" in chunk for chunk in chunks)
        assert chunks[-1] == "[DONE]"


class TestConfigAlignment:
    """阶段 9 完善：配置对齐 Java 默认值。"""

    def test_min_score_short_matches_java_default(self) -> None:
        """Java KnowledgeBaseQueryProperties.Search.minScoreShort = 0.25。"""
        settings = get_settings()
        assert settings.rag_search_min_score_short == 0.25
