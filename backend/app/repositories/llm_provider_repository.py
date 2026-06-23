from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.llm_global_setting import LlmGlobalSetting
from app.models.llm_provider import LlmProviderConfig


class LlmProviderRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, provider: LlmProviderConfig) -> LlmProviderConfig:
        self.session.add(provider)
        return provider

    def count(self) -> int:
        statement = select(func.count()).select_from(LlmProviderConfig)
        return self.session.scalar(statement) or 0

    def exists(self, provider_id: str) -> bool:
        return self.get(provider_id) is not None

    def get(self, provider_id: str) -> LlmProviderConfig | None:
        return self.session.get(LlmProviderConfig, provider_id)

    def list_all(self) -> list[LlmProviderConfig]:
        statement = select(LlmProviderConfig).order_by(LlmProviderConfig.id.asc())
        return list(self.session.scalars(statement).all())

    def list_enabled(self) -> list[LlmProviderConfig]:
        statement = (
            select(LlmProviderConfig)
            .where(LlmProviderConfig.enabled.is_(True))
            .order_by(LlmProviderConfig.id.asc())
        )
        return list(self.session.scalars(statement).all())

    def delete(self, provider: LlmProviderConfig) -> None:
        self.session.delete(provider)


class LlmGlobalSettingRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def save(self, setting: LlmGlobalSetting) -> LlmGlobalSetting:
        self.session.add(setting)
        return setting

    def exists_singleton(self) -> bool:
        return self.get_singleton() is not None

    def get_singleton(self) -> LlmGlobalSetting | None:
        return self.session.get(LlmGlobalSetting, LlmGlobalSetting.SINGLETON_ID)
