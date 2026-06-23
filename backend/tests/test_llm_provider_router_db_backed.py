from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import get_llm_provider_service
from app.core.config import Settings
from app.db.base import Base
from app.db.session import build_session_factory
from app.main import create_app
from app.models.llm_global_setting import LlmGlobalSetting
from app.models.llm_provider import LlmProviderConfig
from app.repositories.llm_provider_repository import (
    LlmGlobalSettingRepository,
    LlmProviderRepository,
)
from app.services.api_key_encryption_service import ApiKeyEncryptionService
from app.services.llm_provider_runtime import bootstrap_llm_providers_if_enabled
from app.services.llm_provider_service import LlmProviderService


def build_sqlite_session_factory() -> tuple[sessionmaker[Session], object]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return build_session_factory(engine), engine


def write_application_yml(tmp_path: Path) -> Path:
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


def test_llm_provider_router_can_use_db_backed_dependency(tmp_path: Path) -> None:
    session_factory, engine = build_sqlite_session_factory()
    application_yml = write_application_yml(tmp_path)
    encryption_service = ApiKeyEncryptionService(api_key_encryption_key="router-key")
    with session_factory() as session:
        encrypted = encryption_service.encrypt("router-secret")
        LlmProviderRepository(session).add(
            LlmProviderConfig(
                id="router-db",
                base_url="https://router-db.example.com/v1",
                api_key_nonce=encrypted.nonce,
                api_key_ciphertext=encrypted.ciphertext,
                model="router-model",
                embedding_model="router-embedding",
                embedding_dimensions=1024,
                supports_embedding=True,
                enabled=True,
                builtin=True,
            )
        )
        LlmGlobalSettingRepository(session).save(
            LlmGlobalSetting(
                default_chat_provider_id="router-db",
                default_embedding_provider_id="router-db",
            )
        )
        session.commit()

    def override_llm_provider_service():
        with session_factory() as session:
            yield LlmProviderService(
                application_yml,
                provider_repository=LlmProviderRepository(session),
                global_setting_repository=LlmGlobalSettingRepository(session),
                encryption_service=encryption_service,
            )

    app = create_app()
    app.dependency_overrides[get_llm_provider_service] = override_llm_provider_service
    client = TestClient(app)

    response = client.get("/api/llm-provider/list")

    assert response.status_code == 200
    payload = response.json()
    assert payload["code"] == 200
    assert payload["data"][0]["id"] == "router-db"
    assert payload["data"][0]["maskedApiKey"] == "rou***ret"
    assert payload["data"][0]["defaultChatProvider"] is True
    app.dependency_overrides.clear()
    engine.dispose()


def test_bootstrap_helper_is_disabled_by_default() -> None:
    session_factory, engine = build_sqlite_session_factory()
    settings = Settings(llm_provider_db_enabled=False, llm_provider_api_key_encryption_key="key")

    did_bootstrap = bootstrap_llm_providers_if_enabled(settings, session_factory)

    with session_factory() as session:
        assert did_bootstrap is False
        assert LlmProviderRepository(session).count() == 0
        assert LlmGlobalSettingRepository(session).get_singleton() is None
    engine.dispose()


def test_bootstrap_helper_seeds_when_enabled() -> None:
    session_factory, engine = build_sqlite_session_factory()
    settings = Settings(
        llm_provider_db_enabled=True,
        llm_provider_bootstrap_enabled=True,
        llm_provider_api_key_encryption_key="bootstrap-router-key",
    )

    did_bootstrap = bootstrap_llm_providers_if_enabled(settings, session_factory)

    with session_factory() as session:
        provider_repository = LlmProviderRepository(session)
        global_setting_repository = LlmGlobalSettingRepository(session)
        assert did_bootstrap is True
        assert provider_repository.count() > 0
        assert global_setting_repository.get_singleton() is not None
    engine.dispose()
