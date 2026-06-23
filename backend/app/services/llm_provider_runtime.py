from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.session import SessionLocal, session_scope
from app.repositories.llm_provider_repository import (
    LlmGlobalSettingRepository,
    LlmProviderRepository,
)
from app.services.api_key_encryption_service import ApiKeyEncryptionService
from app.services.llm_provider_bootstrap_service import LlmProviderBootstrapService
from app.services.llm_provider_service import LlmProviderService


def build_api_key_encryption_service(settings: Settings) -> ApiKeyEncryptionService:
    return ApiKeyEncryptionService(
        api_key_encryption_key=settings.resolved_llm_provider_api_key_encryption_key(),
        require_encryption_key=settings.resolved_llm_provider_require_encryption_key(),
        allow_fallback_encryption_key=settings.resolved_llm_provider_allow_fallback_encryption_key(),
    )


def build_llm_provider_service(
    settings: Settings,
    session: Session | None = None,
) -> LlmProviderService:
    if session is None:
        return LlmProviderService(settings.resolved_application_yml())
    return LlmProviderService(
        settings.resolved_application_yml(),
        provider_repository=LlmProviderRepository(session),
        global_setting_repository=LlmGlobalSettingRepository(session),
        encryption_service=build_api_key_encryption_service(settings),
    )


def bootstrap_llm_providers(settings: Settings, session: Session) -> None:
    bootstrap_service = LlmProviderBootstrapService(
        application_yml=settings.resolved_application_yml(),
        provider_repository=LlmProviderRepository(session),
        global_setting_repository=LlmGlobalSettingRepository(session),
        encryption_service=build_api_key_encryption_service(settings),
    )
    bootstrap_service.seed_providers_if_necessary()


def bootstrap_llm_providers_if_enabled(
    settings: Settings,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> bool:
    if not settings.llm_provider_db_enabled or not settings.llm_provider_bootstrap_enabled:
        return False
    with session_scope(session_factory) as session:
        bootstrap_llm_providers(settings, session)
    return True
