from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_llm_provider_service
from app.core.errors import BusinessError
from app.db.base import Base
from app.db.session import build_session_factory, session_scope
from app.main import create_app
from app.models.llm_global_setting import LlmGlobalSetting
from app.models.llm_provider import LlmProviderConfig
from app.repositories.llm_provider_repository import (
    LlmGlobalSettingRepository,
    LlmProviderRepository,
)
from app.schemas.llm_provider import CreateProviderRequest, DefaultProvider, UpdateProviderRequest
from app.services.api_key_encryption_service import ApiKeyEncryptionService
from app.services.llm_provider_service import LlmProviderService


@pytest.fixture
def db_session() -> Session:
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    with session_factory() as session:
        yield session
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def application_yml(tmp_path: Path) -> Path:
    path = tmp_path / "application.yml"
    path.write_text(
        """
app:
  ai:
    embedding-dimensions: 1024
    default-provider: legacy
    providers:
      legacy:
        base-url: https://legacy.example.com/v1
        api-key: legacy-key
        model: legacy-model
""".strip(),
        encoding="utf-8",
    )
    return path


@pytest.fixture
def encryption_service() -> ApiKeyEncryptionService:
    return ApiKeyEncryptionService(api_key_encryption_key="write-key")


def make_service(
    application_yml: Path,
    session: Session,
    encryption_service: ApiKeyEncryptionService,
) -> LlmProviderService:
    return LlmProviderService(
        application_yml,
        provider_repository=LlmProviderRepository(session),
        global_setting_repository=LlmGlobalSettingRepository(session),
        encryption_service=encryption_service,
    )


def add_provider(
    session: Session,
    encryption_service: ApiKeyEncryptionService,
    provider_id: str,
    api_key: str = "secret",
    *,
    supports_embedding: bool = False,
    embedding_model: str | None = None,
) -> LlmProviderConfig:
    encrypted = encryption_service.encrypt(api_key)
    provider = LlmProviderConfig(
        id=provider_id,
        base_url=f"https://{provider_id}.example.com/v1",
        api_key_nonce=encrypted.nonce,
        api_key_ciphertext=encrypted.ciphertext,
        model=f"{provider_id}-model",
        embedding_model=embedding_model,
        embedding_dimensions=1024,
        supports_embedding=supports_embedding,
        enabled=True,
        builtin=False,
    )
    LlmProviderRepository(session).add(provider)
    return provider


def save_global_setting(
    session: Session,
    chat_provider_id: str,
    embedding_provider_id: str,
) -> None:
    LlmGlobalSettingRepository(session).save(
        LlmGlobalSetting(
            default_chat_provider_id=chat_provider_id,
            default_embedding_provider_id=embedding_provider_id,
        )
    )


def test_create_provider_writes_encrypted_provider(
    application_yml: Path,
    db_session: Session,
    encryption_service: ApiKeyEncryptionService,
) -> None:
    service = make_service(application_yml, db_session, encryption_service)

    service.create_provider(
        CreateProviderRequest(
            id="custom",
            baseUrl=" https://custom.example.com/v1 ",
            apiKey="custom-secret",
            model="custom-model",
            embeddingModel="text-embedding-v3",
            supportsEmbedding=None,
            temperature=0.2,
        )
    )

    provider = LlmProviderRepository(db_session).get("custom")
    assert provider is not None
    assert provider.base_url == "https://custom.example.com/v1"
    assert provider.model == "custom-model"
    assert provider.embedding_model == "text-embedding-v3"
    assert provider.embedding_dimensions == 1024
    assert provider.supports_embedding is True
    assert provider.enabled is True
    assert provider.builtin is False
    assert provider.temperature == 0.2
    assert provider.api_key_ciphertext != "custom-secret"
    assert encryption_service.decrypt(provider.api_key_nonce, provider.api_key_ciphertext) == "custom-secret"


def test_create_provider_rejects_duplicate_and_invalid_embedding(
    application_yml: Path,
    db_session: Session,
    encryption_service: ApiKeyEncryptionService,
) -> None:
    add_provider(db_session, encryption_service, "custom")
    service = make_service(application_yml, db_session, encryption_service)

    with pytest.raises(BusinessError) as duplicate:
        service.create_provider(
            CreateProviderRequest(
                id="custom",
                baseUrl="https://custom.example.com/v1",
                apiKey="secret",
                model="model",
            )
        )
    assert duplicate.value.code == 11002

    with pytest.raises(BusinessError) as missing_model:
        service.create_provider(
            CreateProviderRequest(
                id="embedding",
                baseUrl="https://embedding.example.com/v1",
                apiKey="secret",
                model="model",
                supportsEmbedding=True,
            )
        )
    assert missing_model.value.code == 400
    assert "embeddingModel" in missing_model.value.message


def test_update_provider_updates_fields_and_preserves_api_key_when_omitted(
    application_yml: Path,
    db_session: Session,
    encryption_service: ApiKeyEncryptionService,
) -> None:
    add_provider(db_session, encryption_service, "custom", "old-secret")
    service = make_service(application_yml, db_session, encryption_service)

    service.update_provider(
        "custom",
        UpdateProviderRequest(
            baseUrl=" https://updated.example.com/v1 ",
            model="updated-model",
            embeddingModel="updated-embedding",
            supportsEmbedding=True,
            temperature=0.7,
        ),
    )

    provider = LlmProviderRepository(db_session).get("custom")
    assert provider is not None
    assert provider.base_url == "https://updated.example.com/v1"
    assert provider.model == "updated-model"
    assert provider.embedding_model == "updated-embedding"
    assert provider.supports_embedding is True
    assert provider.temperature == 0.7
    assert encryption_service.decrypt(provider.api_key_nonce, provider.api_key_ciphertext) == "old-secret"


def test_update_provider_rejects_blank_api_key_and_can_rotate_secret(
    application_yml: Path,
    db_session: Session,
    encryption_service: ApiKeyEncryptionService,
) -> None:
    add_provider(db_session, encryption_service, "custom", "old-secret")
    service = make_service(application_yml, db_session, encryption_service)

    with pytest.raises(BusinessError) as exc_info:
        service.update_provider("custom", UpdateProviderRequest(apiKey=" "))
    assert exc_info.value.code == 400
    assert "apiKey 不能为空字符串" in exc_info.value.message

    service.update_provider("custom", UpdateProviderRequest(apiKey="new-secret"))

    provider = LlmProviderRepository(db_session).get("custom")
    assert provider is not None
    assert encryption_service.decrypt(provider.api_key_nonce, provider.api_key_ciphertext) == "new-secret"


def test_default_provider_updates_and_delete_protection(
    application_yml: Path,
    db_session: Session,
    encryption_service: ApiKeyEncryptionService,
) -> None:
    add_provider(db_session, encryption_service, "default-chat")
    add_provider(db_session, encryption_service, "other")
    add_provider(db_session, encryption_service, "disposable")
    save_global_setting(db_session, "default-chat", "default-chat")
    service = make_service(application_yml, db_session, encryption_service)

    service.update_default_provider(DefaultProvider(defaultProvider="other"))

    setting = LlmGlobalSettingRepository(db_session).get_singleton()
    assert setting is not None
    assert setting.default_chat_provider_id == "other"

    with pytest.raises(BusinessError) as exc_info:
        service.delete_provider("other")
    assert exc_info.value.code == 11007

    service.delete_provider("disposable")
    db_session.flush()
    assert LlmProviderRepository(db_session).get("disposable") is None


def test_update_default_embedding_provider_requires_embedding_support(
    application_yml: Path,
    db_session: Session,
    encryption_service: ApiKeyEncryptionService,
) -> None:
    add_provider(db_session, encryption_service, "chat-only")
    add_provider(
        db_session,
        encryption_service,
        "embedding",
        supports_embedding=True,
        embedding_model="text-embedding-v3",
    )
    save_global_setting(db_session, "chat-only", "embedding")
    service = make_service(application_yml, db_session, encryption_service)

    with pytest.raises(BusinessError) as exc_info:
        service.update_default_embedding_provider(
            DefaultProvider(defaultProvider=None, defaultEmbeddingProvider="chat-only")
        )
    assert exc_info.value.code == 400
    assert "不支持 Embedding" in exc_info.value.message

    service.update_default_embedding_provider(
        DefaultProvider(defaultProvider=None, defaultEmbeddingProvider="embedding")
    )

    setting = LlmGlobalSettingRepository(db_session).get_singleton()
    assert setting is not None
    assert setting.default_embedding_provider_id == "embedding"


def test_router_create_provider_commits_with_db_backed_dependency(tmp_path: Path) -> None:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = build_session_factory(engine)
    application_yml = tmp_path / "application.yml"
    application_yml.write_text("app:\n  ai:\n    providers: {}\n", encoding="utf-8")
    encryption_service = ApiKeyEncryptionService(api_key_encryption_key="router-write-key")

    def override_llm_provider_service():
        with session_scope(session_factory) as session:
            yield LlmProviderService(
                application_yml,
                provider_repository=LlmProviderRepository(session),
                global_setting_repository=LlmGlobalSettingRepository(session),
                encryption_service=encryption_service,
            )

    app = create_app()
    app.dependency_overrides[get_llm_provider_service] = override_llm_provider_service
    client = TestClient(app)

    response = client.post(
        "/api/llm-provider",
        json={
            "id": "router-write",
            "baseUrl": "https://router-write.example.com/v1",
            "apiKey": "router-secret",
            "model": "router-model",
        },
    )

    assert response.status_code == 200
    assert response.json()["code"] == 200
    with session_factory() as session:
        provider = LlmProviderRepository(session).get("router-write")
        assert provider is not None
        assert encryption_service.decrypt(provider.api_key_nonce, provider.api_key_ciphertext) == "router-secret"
    app.dependency_overrides.clear()
    engine.dispose()
