from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.base import Base
from app.models.llm_global_setting import LlmGlobalSetting
from app.models.llm_provider import LlmProviderConfig
from app.repositories.llm_provider_repository import (
    LlmGlobalSettingRepository,
    LlmProviderRepository,
)
from app.services.api_key_encryption_service import ApiKeyEncryptionService
from app.services.llm_provider_bootstrap_service import LlmProviderBootstrapService


@pytest.fixture
def db_session() -> Session:
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    with session_factory() as session:
        yield session
    Base.metadata.drop_all(engine)
    engine.dispose()


def write_application_yml(tmp_path: Path, content: str) -> Path:
    path = tmp_path / "application.yml"
    path.write_text(content.strip(), encoding="utf-8")
    return path


def make_bootstrap(
    application_yml: Path,
    session: Session,
    encryption_service: ApiKeyEncryptionService,
) -> LlmProviderBootstrapService:
    return LlmProviderBootstrapService(
        application_yml=application_yml,
        provider_repository=LlmProviderRepository(session),
        global_setting_repository=LlmGlobalSettingRepository(session),
        encryption_service=encryption_service,
    )


def test_bootstrap_seeds_builtin_providers_and_global_setting(
    tmp_path: Path,
    db_session: Session,
) -> None:
    application_yml = write_application_yml(
        tmp_path,
        """
app:
  ai:
    default-provider: dashscope
    default-embedding-provider: dashscope
    embedding-dimensions: 2048
    providers:
      dashscope:
        base-url: https://dashscope.example.com/v1
        api-key: secret-key
        model: qwen
        embedding-model: text-embedding-v3
      lmstudio:
        base-url: http://localhost:1234
        api-key:
        model: local-model
        supports-embedding: false
      invalid:
        base-url:
        model:
""",
    )
    encryption_service = ApiKeyEncryptionService(api_key_encryption_key="bootstrap-key")
    bootstrap = make_bootstrap(application_yml, db_session, encryption_service)

    bootstrap.seed_providers_if_necessary()

    providers = LlmProviderRepository(db_session).list_all()
    assert [provider.id for provider in providers] == ["dashscope", "lmstudio"]

    dashscope = LlmProviderRepository(db_session).get("dashscope")
    assert dashscope is not None
    assert dashscope.base_url == "https://dashscope.example.com/v1"
    assert dashscope.model == "qwen"
    assert dashscope.embedding_model == "text-embedding-v3"
    assert dashscope.embedding_dimensions == 2048
    assert dashscope.supports_embedding is True
    assert dashscope.enabled is True
    assert dashscope.builtin is True
    assert dashscope.api_key_ciphertext != "secret-key"
    assert encryption_service.decrypt(dashscope.api_key_nonce, dashscope.api_key_ciphertext) == "secret-key"

    lmstudio = LlmProviderRepository(db_session).get("lmstudio")
    assert lmstudio is not None
    assert lmstudio.supports_embedding is False
    assert lmstudio.embedding_dimensions == 2048
    assert encryption_service.decrypt(lmstudio.api_key_nonce, lmstudio.api_key_ciphertext) == ""

    setting = LlmGlobalSettingRepository(db_session).get_singleton()
    assert setting is not None
    assert setting.default_chat_provider_id == "dashscope"
    assert setting.default_embedding_provider_id == "dashscope"


def test_bootstrap_does_not_reseed_when_provider_table_has_rows(
    tmp_path: Path,
    db_session: Session,
) -> None:
    provider_repository = LlmProviderRepository(db_session)
    provider_repository.add(
        LlmProviderConfig(
            id="existing",
            base_url="https://existing.example.com/v1",
            api_key_ciphertext="ciphertext",
            api_key_nonce="nonce",
            model="existing-model",
            supports_embedding=True,
            embedding_model="existing-embedding",
            embedding_dimensions=1024,
            enabled=True,
            builtin=False,
        )
    )
    db_session.commit()
    application_yml = write_application_yml(
        tmp_path,
        """
app:
  ai:
    default-provider: dashscope
    default-embedding-provider: dashscope
    embedding-dimensions: 1024
    providers:
      dashscope:
        base-url: https://dashscope.example.com/v1
        api-key: secret-key
        model: qwen
        embedding-model: text-embedding-v3
""",
    )
    bootstrap = make_bootstrap(
        application_yml,
        db_session,
        ApiKeyEncryptionService(api_key_encryption_key="bootstrap-key"),
    )

    bootstrap.seed_providers_if_necessary()

    providers = LlmProviderRepository(db_session).list_all()
    assert [provider.id for provider in providers] == ["existing"]
    setting = LlmGlobalSettingRepository(db_session).get_singleton()
    assert setting is not None
    assert setting.default_chat_provider_id == "existing"
    assert setting.default_embedding_provider_id == "existing"


def test_bootstrap_keeps_existing_global_setting(
    tmp_path: Path,
    db_session: Session,
) -> None:
    provider_repository = LlmProviderRepository(db_session)
    provider_repository.add(
        LlmProviderConfig(
            id="existing",
            base_url="https://existing.example.com/v1",
            api_key_ciphertext="ciphertext",
            api_key_nonce="nonce",
            model="existing-model",
            supports_embedding=False,
            enabled=True,
            builtin=False,
        )
    )
    setting_repository = LlmGlobalSettingRepository(db_session)
    setting_repository.save(
        LlmGlobalSetting(
            default_chat_provider_id="existing",
            default_embedding_provider_id="existing",
        )
    )
    db_session.commit()
    application_yml = write_application_yml(
        tmp_path,
        """
app:
  ai:
    default-provider: dashscope
    providers:
      dashscope:
        base-url: https://dashscope.example.com/v1
        api-key: secret-key
        model: qwen
""",
    )
    bootstrap = make_bootstrap(
        application_yml,
        db_session,
        ApiKeyEncryptionService(api_key_encryption_key="bootstrap-key"),
    )

    bootstrap.seed_providers_if_necessary()

    setting = LlmGlobalSettingRepository(db_session).get_singleton()
    assert setting is not None
    assert setting.default_chat_provider_id == "existing"
    assert setting.default_embedding_provider_id == "existing"
