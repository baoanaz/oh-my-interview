import os
import re
from pathlib import Path
from typing import Any

import yaml

from app.core.errors import BusinessError, ErrorCode
from app.models.llm_global_setting import LlmGlobalSetting
from app.models.llm_provider import LlmProviderConfig
from app.repositories.llm_provider_repository import (
    LlmGlobalSettingRepository,
    LlmProviderRepository,
)
from app.services.api_key_encryption_service import ApiKeyEncryptionService


class LlmProviderBootstrapService:
    PLACEHOLDER_PATTERN = re.compile(r"^\$\{([^}:]+)(?::([^}]*))?}$")
    DEFAULT_EMBEDDING_DIMENSIONS = 1024

    def __init__(
        self,
        *,
        application_yml: Path,
        provider_repository: LlmProviderRepository,
        global_setting_repository: LlmGlobalSettingRepository,
        encryption_service: ApiKeyEncryptionService,
    ) -> None:
        self.application_yml = application_yml
        self.provider_repository = provider_repository
        self.global_setting_repository = global_setting_repository
        self.encryption_service = encryption_service

    def seed_providers_if_necessary(self) -> None:
        app_ai = self._app_ai()
        if self.provider_repository.count() == 0:
            self._seed_providers(app_ai)
        self._ensure_global_setting(app_ai)

    def _seed_providers(self, app_ai: dict[str, Any]) -> None:
        providers = app_ai.get("providers") or {}
        if not isinstance(providers, dict):
            raise BusinessError(ErrorCode.PROVIDER_CONFIG_READ_FAILED, "Provider 配置格式错误")

        default_embedding_dimensions = self._int_value(
            app_ai.get("embedding-dimensions"),
            self.DEFAULT_EMBEDDING_DIMENSIONS,
        )
        for provider_id, config in providers.items():
            if not isinstance(config, dict):
                continue
            normalized_id = self._trim_or_none(provider_id)
            base_url = self._trim_or_none(config.get("base-url"))
            model = self._trim_or_none(config.get("model"))
            if normalized_id is None or base_url is None or model is None:
                continue

            embedding_model = self._trim_or_none(config.get("embedding-model"))
            configured_supports_embedding = self._optional_bool_value(config.get("supports-embedding"))
            supports_embedding = configured_supports_embedding is True or embedding_model is not None
            encrypted = self.encryption_service.encrypt(self._string_value(config.get("api-key")))
            self.provider_repository.add(
                LlmProviderConfig(
                    id=normalized_id,
                    base_url=base_url,
                    api_key_nonce=encrypted.nonce,
                    api_key_ciphertext=encrypted.ciphertext,
                    model=model,
                    embedding_model=embedding_model,
                    embedding_dimensions=self._int_value(
                        config.get("embedding-dimensions"),
                        default_embedding_dimensions,
                    ),
                    supports_embedding=supports_embedding,
                    temperature=self._optional_float_value(config.get("temperature")),
                    enabled=True,
                    builtin=True,
                )
            )

    def _ensure_global_setting(self, app_ai: dict[str, Any]) -> None:
        if self.global_setting_repository.exists_singleton():
            return

        providers = self.provider_repository.list_all()
        fallback_provider = providers[0].id if providers else "dashscope"
        default_chat_provider = self._resolve_existing_provider(
            self._string_value(app_ai.get("default-provider")),
            fallback_provider,
        )
        configured_embedding_provider = (
            self._trim_or_none(app_ai.get("default-embedding-provider")) or default_chat_provider
        )
        default_embedding_provider = self._resolve_existing_embedding_provider(
            configured_embedding_provider,
            default_chat_provider,
        )
        self.global_setting_repository.save(
            LlmGlobalSetting(
                id=LlmGlobalSetting.SINGLETON_ID,
                default_chat_provider_id=default_chat_provider,
                default_embedding_provider_id=default_embedding_provider,
            )
        )

    def _resolve_existing_provider(self, preferred_provider: str, fallback_provider: str) -> str:
        if self._trim_or_none(preferred_provider) and self.provider_repository.exists(preferred_provider):
            return preferred_provider
        return fallback_provider

    def _resolve_existing_embedding_provider(
        self,
        preferred_provider: str,
        fallback_provider: str,
    ) -> str:
        provider = self.provider_repository.get(preferred_provider)
        if provider is not None and self._can_provide_embedding(provider):
            return provider.id
        for candidate in self.provider_repository.list_all():
            if self._can_provide_embedding(candidate):
                return candidate.id
        return fallback_provider

    def _can_provide_embedding(self, provider: LlmProviderConfig) -> bool:
        return (
            provider.enabled
            and provider.supports_embedding
            and self._trim_or_none(provider.embedding_model) is not None
        )

    def _load_config(self) -> dict[str, Any]:
        if not self.application_yml.exists():
            raise BusinessError(
                ErrorCode.PROVIDER_CONFIG_READ_FAILED,
                f"application.yml 不存在: {self.application_yml}",
            )
        try:
            data = yaml.safe_load(self.application_yml.read_text(encoding="utf-8")) or {}
        except OSError as exc:
            raise BusinessError(
                ErrorCode.PROVIDER_CONFIG_READ_FAILED,
                f"读取 application.yml 失败: {self.application_yml}",
            ) from exc
        if not isinstance(data, dict):
            raise BusinessError(ErrorCode.PROVIDER_CONFIG_READ_FAILED, "application.yml 格式错误")
        return self._resolve_placeholders(data)

    def _resolve_placeholders(self, value: Any) -> Any:
        if isinstance(value, dict):
            return {key: self._resolve_placeholders(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self._resolve_placeholders(item) for item in value]
        if isinstance(value, str):
            matcher = self.PLACEHOLDER_PATTERN.match(value)
            if matcher is None:
                return value
            env_key, default = matcher.group(1), matcher.group(2)
            return os.environ.get(env_key, default or "")
        return value

    def _app_ai(self) -> dict[str, Any]:
        config = self._load_config()
        app = config.get("app")
        if not isinstance(app, dict):
            raise BusinessError(ErrorCode.PROVIDER_CONFIG_READ_FAILED, "app 配置不存在")
        ai = app.get("ai")
        if not isinstance(ai, dict):
            raise BusinessError(ErrorCode.PROVIDER_CONFIG_READ_FAILED, "app.ai 配置不存在")
        return ai

    def _trim_or_none(self, value: Any) -> str | None:
        if value is None:
            return None
        normalized = str(value).strip()
        return normalized or None

    def _string_value(self, value: Any) -> str:
        return "" if value is None else str(value)

    def _int_value(self, value: Any, default: int) -> int:
        if value is None or value == "":
            return default
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return default
        return parsed if parsed > 0 else default

    def _optional_float_value(self, value: Any) -> float | None:
        if value is None or value == "":
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _optional_bool_value(self, value: Any) -> bool | None:
        if value is None or value == "":
            return None
        if isinstance(value, bool):
            return value
        normalized = str(value).strip().lower()
        if normalized in {"true", "1", "yes", "y"}:
            return True
        if normalized in {"false", "0", "no", "n"}:
            return False
        return None
