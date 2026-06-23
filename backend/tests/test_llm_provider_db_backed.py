from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import BusinessError
from app.db.base import Base
from app.models.llm_global_setting import LlmGlobalSetting
from app.models.llm_provider import LlmProviderConfig
from app.repositories.llm_provider_repository import (
    LlmGlobalSettingRepository,
    LlmProviderRepository,
)
from app.services.api_key_encryption_service import ApiKeyEncryptionService
from app.services.llm_provider_service import LlmProviderService, ProviderRuntimeConfig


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


def add_provider(
    session: Session,
    encryption_service: ApiKeyEncryptionService,
    provider_id: str,
    api_key: str,
    *,
    supports_embedding: bool = False,
    embedding_model: str | None = None,
) -> None:
    encrypted = encryption_service.encrypt(api_key)
    LlmProviderRepository(session).add(
        LlmProviderConfig(
            id=provider_id,
            base_url=f"https://{provider_id}.example.com/v1",
            api_key_nonce=encrypted.nonce,
            api_key_ciphertext=encrypted.ciphertext,
            model=f"{provider_id}-model",
            embedding_model=embedding_model,
            embedding_dimensions=1024,
            supports_embedding=supports_embedding,
            temperature=0.3,
            enabled=True,
            builtin=True,
        )
    )


def make_db_backed_service(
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


def test_list_providers_prefers_database_when_repositories_are_available(
    application_yml: Path,
    db_session: Session,
) -> None:
    encryption_service = ApiKeyEncryptionService(api_key_encryption_key="db-key")
    add_provider(
        db_session,
        encryption_service,
        "dashscope",
        "dashscope-secret",
        supports_embedding=True,
        embedding_model="text-embedding-v3",
    )
    add_provider(db_session, encryption_service, "lmstudio", "local")
    LlmGlobalSettingRepository(db_session).save(
        LlmGlobalSetting(
            default_chat_provider_id="lmstudio",
            default_embedding_provider_id="dashscope",
        )
    )
    service = make_db_backed_service(application_yml, db_session, encryption_service)

    providers = service.list_providers()

    assert [provider.id for provider in providers] == ["dashscope", "lmstudio"]
    dashscope = providers[0]
    assert dashscope.baseUrl == "https://dashscope.example.com/v1"
    assert dashscope.maskedApiKey == "das***ret"
    assert dashscope.embeddingModel == "text-embedding-v3"
    assert dashscope.supportsEmbedding is True
    assert dashscope.defaultChatProvider is False
    assert dashscope.defaultEmbeddingProvider is True
    lmstudio = providers[1]
    assert lmstudio.maskedApiKey == "***"
    assert lmstudio.defaultChatProvider is True


def test_get_default_provider_and_runtime_config_from_database(
    application_yml: Path,
    db_session: Session,
) -> None:
    encryption_service = ApiKeyEncryptionService(api_key_encryption_key="db-key")
    add_provider(
        db_session,
        encryption_service,
        "dashscope",
        "dashscope-secret",
        supports_embedding=True,
        embedding_model="text-embedding-v3",
    )
    LlmGlobalSettingRepository(db_session).save(
        LlmGlobalSetting(
            default_chat_provider_id="dashscope",
            default_embedding_provider_id="dashscope",
        )
    )
    service = make_db_backed_service(application_yml, db_session, encryption_service)

    default_provider = service.get_default_provider()
    runtime_config = service.get_runtime_config()

    assert default_provider.defaultProvider == "dashscope"
    assert default_provider.defaultEmbeddingProvider == "dashscope"
    assert runtime_config == ProviderRuntimeConfig(
        id="dashscope",
        base_url="https://dashscope.example.com/v1",
        api_key="dashscope-secret",
        model="dashscope-model",
        embedding_model="text-embedding-v3",
        embedding_dimensions=1024,
        supports_embedding=True,
        temperature=0.3,
    )


def test_db_backed_provider_test_uses_decrypted_runtime_config(
    application_yml: Path,
    db_session: Session,
) -> None:
    encryption_service = ApiKeyEncryptionService(api_key_encryption_key="db-key")
    add_provider(db_session, encryption_service, "dashscope", "dashscope-secret")
    LlmGlobalSettingRepository(db_session).save(
        LlmGlobalSetting(
            default_chat_provider_id="dashscope",
            default_embedding_provider_id="dashscope",
        )
    )
    service = make_db_backed_service(application_yml, db_session, encryption_service)
    captured: list[ProviderRuntimeConfig] = []

    result = service.test_provider("dashscope", lambda config: captured.append(config))

    assert result.success is True
    assert result.model == "dashscope-model"
    assert captured[0].api_key == "dashscope-secret"


def test_db_backed_service_requires_global_setting(
    application_yml: Path,
    db_session: Session,
) -> None:
    encryption_service = ApiKeyEncryptionService(api_key_encryption_key="db-key")
    add_provider(db_session, encryption_service, "dashscope", "dashscope-secret")
    service = make_db_backed_service(application_yml, db_session, encryption_service)

    with pytest.raises(BusinessError) as exc_info:
        service.get_default_provider()

    assert exc_info.value.code == 11004
    assert "默认 Provider 配置未初始化" in exc_info.value.message
