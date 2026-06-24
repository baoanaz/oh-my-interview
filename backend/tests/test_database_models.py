from datetime import datetime

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session, sessionmaker

from app.db.base import Base
from app.models.knowledge_base_vector import VectorStoreEntry
from app.models.llm_global_setting import LlmGlobalSetting
from app.models.llm_provider import LlmProviderConfig
from app.repositories.llm_provider_repository import (
    LlmGlobalSettingRepository,
    LlmProviderRepository,
)


def make_provider(
    provider_id: str,
    *,
    enabled: bool = True,
    builtin: bool = False,
    supports_embedding: bool = False,
) -> LlmProviderConfig:
    return LlmProviderConfig(
        id=provider_id,
        base_url=f"https://{provider_id}.example.com/v1",
        api_key_ciphertext=f"{provider_id}-ciphertext",
        api_key_nonce=f"{provider_id}-nonce",
        model=f"{provider_id}-model",
        embedding_model="embedding-model" if supports_embedding else None,
        embedding_dimensions=1024 if supports_embedding else None,
        supports_embedding=supports_embedding,
        temperature=0.2,
        enabled=enabled,
        builtin=builtin,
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


def test_model_metadata_matches_java_entity_contract() -> None:
    provider_table = LlmProviderConfig.__table__
    assert provider_table.name == "llm_provider_config"
    assert provider_table.c.id.primary_key is True
    assert provider_table.c.id.type.length == 64
    assert provider_table.c.base_url.name == "base_url"
    assert provider_table.c.base_url.nullable is False
    assert provider_table.c.base_url.type.length == 512
    assert provider_table.c.api_key_ciphertext.nullable is False
    assert provider_table.c.api_key_ciphertext.type.length == 4096
    assert provider_table.c.api_key_nonce.nullable is False
    assert provider_table.c.api_key_nonce.type.length == 64
    assert provider_table.c.model.nullable is False
    assert provider_table.c.model.type.length == 128
    assert provider_table.c.embedding_model.type.length == 128
    assert provider_table.c.supports_embedding.nullable is False
    assert provider_table.c.enabled.nullable is False
    assert provider_table.c.builtin.nullable is False
    assert provider_table.c.created_at.nullable is False
    assert provider_table.c.updated_at.nullable is False

    setting_table = LlmGlobalSetting.__table__
    assert setting_table.name == "llm_global_setting"
    assert setting_table.c.id.primary_key is True
    assert setting_table.c.id.autoincrement is False
    assert setting_table.c.default_chat_provider_id.nullable is False
    assert setting_table.c.default_chat_provider_id.type.length == 64
    assert setting_table.c.default_embedding_provider_id.nullable is False
    assert setting_table.c.default_embedding_provider_id.type.length == 64


def test_metadata_creates_expected_tables() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)

    Base.metadata.create_all(engine)

    inspector = inspect(engine)
    assert set(inspector.get_table_names()) == {
        "interview_answers",
        "interview_schedule",
        "interview_sessions",
        "knowledge_bases",
        "llm_global_setting",
        "llm_provider_config",
        "rag_chat_messages",
        "rag_chat_sessions",
        "rag_session_knowledge_bases",
        "resume_analyses",
        "resumes",
        "vector_store",
        "voice_interview_evaluations",
        "voice_interview_messages",
        "voice_interview_sessions",
    }
    provider_columns = {column["name"] for column in inspector.get_columns("llm_provider_config")}
    assert {
        "id",
        "base_url",
        "api_key_ciphertext",
        "api_key_nonce",
        "model",
        "embedding_model",
        "embedding_dimensions",
        "supports_embedding",
        "temperature",
        "enabled",
        "builtin",
        "created_at",
        "updated_at",
    }.issubset(provider_columns)
    vector_columns = {column["name"] for column in inspector.get_columns("vector_store")}
    assert {"id", "content", "metadata", "embedding"}.issubset(vector_columns)
    assert VectorStoreEntry.__table__.c.id.primary_key is True
    engine.dispose()


def test_provider_repository_lists_enabled_providers_ordered_by_id(db_session: Session) -> None:
    repository = LlmProviderRepository(db_session)
    repository.add(make_provider("zeta", enabled=True))
    repository.add(make_provider("disabled", enabled=False))
    repository.add(make_provider("alpha", enabled=True, supports_embedding=True, builtin=True))
    db_session.commit()

    enabled_providers = repository.list_enabled()

    assert [provider.id for provider in enabled_providers] == ["alpha", "zeta"]
    alpha = repository.get("alpha")
    assert alpha is not None
    assert alpha.base_url == "https://alpha.example.com/v1"
    assert alpha.supports_embedding is True
    assert alpha.builtin is True
    assert isinstance(alpha.created_at, datetime)
    assert isinstance(alpha.updated_at, datetime)
    assert repository.get("missing") is None


def test_global_setting_repository_reads_singleton(db_session: Session) -> None:
    repository = LlmGlobalSettingRepository(db_session)
    repository.save(
        LlmGlobalSetting(
            default_chat_provider_id="dashscope",
            default_embedding_provider_id="dashscope",
        )
    )
    db_session.commit()

    setting = repository.get_singleton()

    assert LlmGlobalSetting.SINGLETON_ID == 1
    assert setting is not None
    assert setting.id == LlmGlobalSetting.SINGLETON_ID
    assert setting.default_chat_provider_id == "dashscope"
    assert setting.default_embedding_provider_id == "dashscope"
    assert isinstance(setting.created_at, datetime)
    assert isinstance(setting.updated_at, datetime)
