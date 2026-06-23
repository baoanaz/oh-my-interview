import os
import re
from collections.abc import Callable
from dataclasses import dataclass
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
from app.schemas.llm_provider import (
    AsrConfig,
    CreateProviderRequest,
    DefaultProvider,
    ProviderConnectivityTestRequest,
    ProviderItem,
    ProviderTestResult,
    TtsConfig,
    UpdateProviderRequest,
)
from app.services.api_key_encryption_service import ApiKeyEncryptionService


@dataclass(frozen=True)
class ProviderRuntimeConfig:
    id: str
    base_url: str
    api_key: str
    model: str
    embedding_model: str | None
    embedding_dimensions: int
    supports_embedding: bool
    temperature: float | None


class LlmProviderService:
    PLACEHOLDER_PATTERN = re.compile(r"^\$\{([^}:]+)(?::([^}]*))?}$")
    DEFAULT_EMBEDDING_DIMENSIONS = 1024
    RECOMMENDED_EMBEDDING_MODELS = {
        "dashscope": "text-embedding-v3",
        "glm": "embedding-3",
        "zhipu": "embedding-3",
        "baidu": "Embedding-V1",
        "minimax": "embo-01",
    }

    def __init__(
        self,
        application_yml: Path,
        *,
        provider_repository: LlmProviderRepository | None = None,
        global_setting_repository: LlmGlobalSettingRepository | None = None,
        encryption_service: ApiKeyEncryptionService | None = None,
    ) -> None:
        self.application_yml = application_yml
        self.provider_repository = provider_repository
        self.global_setting_repository = global_setting_repository
        self.encryption_service = encryption_service
        self._config = self._load_config()

    def list_providers(self) -> list[ProviderItem]:
        if self._is_database_backed():
            setting = self._get_global_setting_or_throw()
            return [
                self._to_provider_item_from_entity(provider, setting)
                for provider in self.provider_repository.list_all()
            ]

        app_ai = self._app_ai()
        providers = app_ai.get("providers") or {}
        if not isinstance(providers, dict):
            raise BusinessError(ErrorCode.PROVIDER_CONFIG_READ_FAILED, "Provider 配置格式错误")

        default_provider = self._string_value(app_ai.get("default-provider")) or "dashscope"
        default_embedding_provider = (
            self._string_value(app_ai.get("default-embedding-provider")) or default_provider
        )
        embedding_dimensions = self._int_value(
            app_ai.get("embedding-dimensions"),
            self.DEFAULT_EMBEDDING_DIMENSIONS,
        )

        result: list[ProviderItem] = []
        for provider_id in sorted(providers):
            config = providers[provider_id]
            if not isinstance(config, dict):
                continue
            result.append(
                self._to_provider_item(
                    provider_id,
                    config,
                    default_provider,
                    default_embedding_provider,
                    embedding_dimensions,
                )
            )
        return result

    def get_provider(self, provider_id: str) -> ProviderItem:
        if self._is_database_backed():
            setting = self._get_global_setting_or_throw()
            provider = self._get_provider_entity_or_throw(provider_id)
            return self._to_provider_item_from_entity(provider, setting)

        for provider in self.list_providers():
            if provider.id == provider_id:
                return provider
        raise BusinessError(ErrorCode.PROVIDER_NOT_FOUND, f"Provider '{provider_id}' 不存在")

    def get_runtime_config(
        self,
        provider_id: str | None = None,
        require_api_key: bool = True,
    ) -> ProviderRuntimeConfig:
        if self._is_database_backed():
            return self._get_database_runtime_config(provider_id, require_api_key=require_api_key)

        app_ai = self._app_ai()
        providers = app_ai.get("providers") or {}
        if not isinstance(providers, dict):
            raise BusinessError(ErrorCode.PROVIDER_CONFIG_READ_FAILED, "Provider 配置格式错误")

        resolved_provider_id = provider_id or self._string_value(app_ai.get("default-provider")) or "dashscope"
        config = providers.get(resolved_provider_id)
        if not isinstance(config, dict):
            raise BusinessError(ErrorCode.PROVIDER_NOT_FOUND, f"Provider '{resolved_provider_id}' 不存在")

        api_key = self._string_value(config.get("api-key"))
        if require_api_key and not api_key:
            raise BusinessError(
                ErrorCode.AI_SERVICE_UNAVAILABLE,
                f"Provider '{resolved_provider_id}' 未配置 apiKey，无法调用 AI 服务",
            )

        embedding_dimensions = self._int_value(
            config.get("embedding-dimensions"),
            self._int_value(app_ai.get("embedding-dimensions"), self.DEFAULT_EMBEDDING_DIMENSIONS),
        )
        embedding_model = self._string_value(config.get("embedding-model")) or None
        configured_supports_embedding = self._optional_bool_value(config.get("supports-embedding"))
        supports_embedding = (
            configured_supports_embedding if configured_supports_embedding is not None
            else embedding_model is not None
        )

        return ProviderRuntimeConfig(
            id=resolved_provider_id,
            base_url=self._string_value(config.get("base-url")),
            api_key=api_key,
            model=self._string_value(config.get("model")),
            embedding_model=embedding_model,
            embedding_dimensions=embedding_dimensions,
            supports_embedding=supports_embedding,
            temperature=self._optional_float_value(config.get("temperature")),
        )

    def test_provider(
        self,
        provider_id: str,
        test_connectivity: Callable[[ProviderRuntimeConfig], None],
    ) -> ProviderTestResult:
        runtime_config = self.get_runtime_config(provider_id, require_api_key=False)
        return self._test_runtime_config(runtime_config, test_connectivity)

    def test_provider_config(
        self,
        request: ProviderConnectivityTestRequest,
        test_connectivity: Callable[[ProviderRuntimeConfig], None],
    ) -> ProviderTestResult:
        provider_id = self._trim_or_none(request.id)
        saved_config: ProviderRuntimeConfig | None = None
        if provider_id is not None:
            try:
                saved_config = self.get_runtime_config(provider_id, require_api_key=False)
            except BusinessError as exc:
                if not self._has_connectivity_test_overrides(request):
                    raise exc

        runtime_config = self._build_test_runtime_config(
            request,
            saved_config=saved_config,
            fallback_provider_id=provider_id or "temporary",
        )
        return self._test_runtime_config(runtime_config, test_connectivity)

    def _test_runtime_config(
        self,
        runtime_config: ProviderRuntimeConfig,
        test_connectivity: Callable[[ProviderRuntimeConfig], None],
    ) -> ProviderTestResult:
        if not runtime_config.base_url:
            return ProviderTestResult(
                success=False,
                message="连接失败: 未配置 baseUrl",
                model=runtime_config.model,
            )
        if not runtime_config.model:
            return ProviderTestResult(
                success=False,
                message="连接失败: 未配置 model",
                model=runtime_config.model,
            )
        if not runtime_config.api_key:
            return ProviderTestResult(
                success=False,
                message=f"连接失败: Provider '{runtime_config.id}' 未配置 apiKey",
                model=runtime_config.model,
            )

        try:
            test_connectivity(runtime_config)
        except BusinessError as exc:
            return ProviderTestResult(
                success=False,
                message=f"连接失败: {exc.message}",
                model=runtime_config.model,
            )
        except Exception as exc:
            return ProviderTestResult(
                success=False,
                message=f"连接失败: {exc}",
                model=runtime_config.model,
            )
        return ProviderTestResult(
            success=True,
            message="连接成功",
            model=runtime_config.model,
        )

    def _has_connectivity_test_overrides(
        self,
        request: ProviderConnectivityTestRequest,
    ) -> bool:
        return any(
            self._trim_or_none(value) is not None
            for value in (request.baseUrl, request.apiKey, request.model)
        ) or request.temperature is not None

    def _build_test_runtime_config(
        self,
        request: ProviderConnectivityTestRequest,
        *,
        saved_config: ProviderRuntimeConfig | None,
        fallback_provider_id: str,
    ) -> ProviderRuntimeConfig:
        base_url = (
            request.baseUrl.strip()
            if request.baseUrl is not None
            else (saved_config.base_url if saved_config is not None else "")
        )
        api_key = (
            request.apiKey.strip()
            if request.apiKey is not None
            else (saved_config.api_key if saved_config is not None else "")
        )
        model = (
            request.model.strip()
            if request.model is not None
            else (saved_config.model if saved_config is not None else "")
        )
        return ProviderRuntimeConfig(
            id=saved_config.id if saved_config is not None else fallback_provider_id,
            base_url=base_url,
            api_key=api_key,
            model=model,
            embedding_model=saved_config.embedding_model if saved_config is not None else None,
            embedding_dimensions=(
                saved_config.embedding_dimensions
                if saved_config is not None
                else self.DEFAULT_EMBEDDING_DIMENSIONS
            ),
            supports_embedding=saved_config.supports_embedding if saved_config is not None else False,
            temperature=request.temperature if request.temperature is not None else (
                saved_config.temperature if saved_config is not None else None
            ),
        )

    def get_default_provider(self) -> DefaultProvider:
        if self._is_database_backed():
            setting = self._get_global_setting_or_throw()
            return DefaultProvider(
                defaultProvider=setting.default_chat_provider_id,
                defaultEmbeddingProvider=setting.default_embedding_provider_id,
            )

        app_ai = self._app_ai()
        default_provider = self._string_value(app_ai.get("default-provider")) or "dashscope"
        default_embedding_provider = (
            self._string_value(app_ai.get("default-embedding-provider")) or default_provider
        )
        return DefaultProvider(
            defaultProvider=default_provider,
            defaultEmbeddingProvider=default_embedding_provider,
        )

    def create_provider(self, request: CreateProviderRequest) -> None:
        if not self._is_database_backed():
            self.reject_provider_write()
        provider_repository = self._provider_repository_or_throw()
        provider_id = self._require_non_blank(request.id, "id")
        if provider_repository.exists(provider_id):
            raise BusinessError(
                ErrorCode.PROVIDER_ALREADY_EXISTS,
                f"Provider '{request.id}' 已存在",
            )

        base_url = self._require_non_blank(request.baseUrl, "baseUrl")
        model = self._require_non_blank(request.model, "model")
        api_key = self._require_non_blank(request.apiKey, "apiKey")
        embedding_model = self._trim_or_none(request.embeddingModel)
        embedding_dimensions = self._resolve_embedding_dimensions(request.embeddingDimensions)
        supports_embedding = (
            request.supportsEmbedding
            if request.supportsEmbedding is not None
            else embedding_model is not None
        )
        self._validate_embedding_config(
            provider_id,
            supports_embedding,
            embedding_model,
            embedding_dimensions,
        )
        encrypted = self._encryption_service_or_throw().encrypt(api_key)
        provider_repository.add(
            LlmProviderConfig(
                id=provider_id,
                base_url=base_url,
                api_key_nonce=encrypted.nonce,
                api_key_ciphertext=encrypted.ciphertext,
                model=model,
                embedding_model=embedding_model,
                embedding_dimensions=embedding_dimensions,
                supports_embedding=supports_embedding,
                temperature=request.temperature,
                enabled=True,
                builtin=False,
            )
        )

    def update_provider(self, provider_id: str, request: UpdateProviderRequest) -> None:
        if not self._is_database_backed():
            self.reject_provider_write()
        provider = self._get_provider_entity_or_throw(provider_id)

        trimmed_base_url = self._trim_or_none(request.baseUrl)
        if request.baseUrl is not None and trimmed_base_url is None:
            raise BusinessError(ErrorCode.BAD_REQUEST, "baseUrl 不能为空字符串")
        trimmed_model = self._trim_or_none(request.model)
        if request.model is not None and trimmed_model is None:
            raise BusinessError(ErrorCode.BAD_REQUEST, "model 不能为空字符串")
        trimmed_api_key = self._trim_or_none(request.apiKey)
        if request.apiKey is not None and trimmed_api_key is None:
            raise BusinessError(ErrorCode.BAD_REQUEST, "apiKey 不能为空字符串")

        if trimmed_base_url is not None:
            provider.base_url = trimmed_base_url
        if trimmed_model is not None:
            provider.model = trimmed_model
        if request.embeddingModel is not None:
            provider.embedding_model = self._trim_or_none(request.embeddingModel)
        if request.embeddingDimensions is not None:
            provider.embedding_dimensions = self._resolve_embedding_dimensions(request.embeddingDimensions)
        if request.supportsEmbedding is not None:
            provider.supports_embedding = request.supportsEmbedding
        self._validate_embedding_config(
            provider.id,
            provider.supports_embedding,
            provider.embedding_model,
            self._resolve_database_embedding_dimensions(provider),
        )
        if request.temperature is not None:
            provider.temperature = request.temperature
        if trimmed_api_key is not None:
            encrypted = self._encryption_service_or_throw().encrypt(trimmed_api_key)
            provider.api_key_nonce = encrypted.nonce
            provider.api_key_ciphertext = encrypted.ciphertext

    def delete_provider(self, provider_id: str) -> None:
        if not self._is_database_backed():
            self.reject_provider_write()
        setting = self._get_global_setting_or_throw()
        if provider_id in {
            setting.default_chat_provider_id,
            setting.default_embedding_provider_id,
        }:
            raise BusinessError(
                ErrorCode.PROVIDER_DEFAULT_CANNOT_DELETE,
                f"默认 Provider '{provider_id}' 不可删除，请先切换默认 Provider",
            )
        provider = self._get_provider_entity_or_throw(provider_id)
        self._provider_repository_or_throw().delete(provider)

    def update_default_provider(self, request: DefaultProvider) -> None:
        if not self._is_database_backed():
            self.reject_provider_write()
        provider_id = self._require_non_blank(request.defaultProvider, "defaultProvider")
        self._get_provider_entity_or_throw(provider_id)
        setting = self._get_global_setting_or_throw()
        setting.default_chat_provider_id = provider_id

    def update_default_embedding_provider(self, request: DefaultProvider) -> None:
        if not self._is_database_backed():
            self.reject_provider_write()
        provider_id = self._require_non_blank(
            request.defaultEmbeddingProvider,
            "defaultEmbeddingProvider",
        )
        provider = self._get_provider_entity_or_throw(provider_id)
        embedding_model = self._trim_or_none(provider.embedding_model)
        if not provider.supports_embedding or embedding_model is None:
            raise BusinessError(
                ErrorCode.BAD_REQUEST,
                f"Provider '{provider_id}' 不支持 Embedding，不能设为默认向量服务",
            )
        self._validate_embedding_config(
            provider_id,
            True,
            embedding_model,
            self._resolve_database_embedding_dimensions(provider),
        )
        setting = self._get_global_setting_or_throw()
        setting.default_embedding_provider_id = provider_id

    def get_asr_config(self) -> AsrConfig:
        qwen = self._qwen_voice_config()
        asr = qwen.get("asr") if isinstance(qwen.get("asr"), dict) else {}
        return AsrConfig(
            url=self._string_value(asr.get("url")) or "wss://dashscope.aliyuncs.com/api-ws/v1/realtime",
            model=self._string_value(asr.get("model")) or "qwen3-asr-flash-realtime",
            maskedApiKey=self._mask_api_key(self._string_value(asr.get("api-key"))),
            language=self._string_value(asr.get("language")) or "zh",
            format=self._string_value(asr.get("format")) or "pcm",
            sampleRate=self._int_value(asr.get("sample-rate"), 16000),
            enableTurnDetection=self._bool_value(asr.get("enable-turn-detection"), True),
            turnDetectionType=self._string_value(asr.get("turn-detection-type")) or "server_vad",
            turnDetectionThreshold=self._float_value(asr.get("turn-detection-threshold"), 0.0),
            turnDetectionSilenceDurationMs=self._int_value(
                asr.get("turn-detection-silence-duration-ms"),
                1000,
            ),
        )

    def get_tts_config(self) -> TtsConfig:
        qwen = self._qwen_voice_config()
        tts = qwen.get("tts") if isinstance(qwen.get("tts"), dict) else {}
        return TtsConfig(
            model=self._string_value(tts.get("model")) or "qwen3-tts-flash-realtime",
            maskedApiKey=self._mask_api_key(self._string_value(tts.get("api-key"))),
            voice=self._string_value(tts.get("voice")) or "Cherry",
            format=self._string_value(tts.get("format")) or "pcm",
            sampleRate=self._int_value(tts.get("sample-rate"), 24000),
            mode=self._string_value(tts.get("mode")) or "commit",
            languageType=self._string_value(tts.get("language-type")) or "Chinese",
            speechRate=self._float_value(tts.get("speech-rate"), 1.0),
            volume=self._int_value(tts.get("volume"), 60),
        )

    def reload_providers(self) -> None:
        self._config = self._load_config()

    def reject_provider_write(self) -> None:
        raise BusinessError(
            ErrorCode.PROVIDER_CONFIG_WRITE_FAILED,
            "Provider 写入配置暂未迁移：等待文件/数据库存储和密钥加密迁移后实现",
        )

    def reject_provider_test(self) -> None:
        raise BusinessError(
            ErrorCode.PROVIDER_TEST_FAILED,
            "Provider 连通性测试暂未迁移：等待 OpenAI 兼容客户端迁移后实现",
        )

    def reject_voice_write(self) -> None:
        raise BusinessError(
            ErrorCode.VOICE_CONFIG_WRITE_FAILED,
            "语音服务配置写入暂未迁移：等待可写配置和服务重载迁移后实现",
        )

    def reject_voice_test(self) -> None:
        raise BusinessError(
            ErrorCode.VOICE_CONFIG_TEST_FAILED,
            "语音服务连通性测试暂未迁移：等待 ASR/TTS 客户端迁移后实现",
        )

    def _to_provider_item(
        self,
        provider_id: str,
        config: dict[str, Any],
        default_provider: str,
        default_embedding_provider: str,
        default_embedding_dimensions: int,
    ) -> ProviderItem:
        embedding_model = self._string_value(config.get("embedding-model")) or None
        configured_supports_embedding = self._optional_bool_value(config.get("supports-embedding"))
        supports_embedding = (
            configured_supports_embedding if configured_supports_embedding is not None
            else embedding_model is not None
        )
        return ProviderItem(
            id=provider_id,
            baseUrl=self._string_value(config.get("base-url")),
            maskedApiKey=self._mask_api_key(self._string_value(config.get("api-key"))),
            model=self._string_value(config.get("model")),
            embeddingModel=embedding_model,
            embeddingDimensions=self._int_value(
                config.get("embedding-dimensions"),
                default_embedding_dimensions,
            ),
            supportsEmbedding=supports_embedding,
            temperature=self._optional_float_value(config.get("temperature")),
            defaultChatProvider=provider_id == default_provider,
            defaultEmbeddingProvider=provider_id == default_embedding_provider,
        )

    def _is_database_backed(self) -> bool:
        return (
            self.provider_repository is not None
            and self.global_setting_repository is not None
            and self.encryption_service is not None
        )

    def _provider_repository_or_throw(self) -> LlmProviderRepository:
        if self.provider_repository is None:
            raise BusinessError(ErrorCode.PROVIDER_CONFIG_READ_FAILED, "Provider Repository 未初始化")
        return self.provider_repository

    def _encryption_service_or_throw(self) -> ApiKeyEncryptionService:
        if self.encryption_service is None:
            raise BusinessError(ErrorCode.PROVIDER_CONFIG_READ_FAILED, "Provider API Key 加密服务未初始化")
        return self.encryption_service

    def _get_global_setting_or_throw(self) -> LlmGlobalSetting:
        if self.global_setting_repository is None:
            raise BusinessError(ErrorCode.PROVIDER_CONFIG_READ_FAILED, "默认 Provider 配置未初始化")
        setting = self.global_setting_repository.get_singleton()
        if setting is None:
            raise BusinessError(
                ErrorCode.PROVIDER_CONFIG_READ_FAILED,
                "默认 Provider 配置未初始化",
            )
        return setting

    def _get_provider_entity_or_throw(self, provider_id: str) -> LlmProviderConfig:
        if self.provider_repository is None:
            raise BusinessError(ErrorCode.PROVIDER_NOT_FOUND, f"Provider '{provider_id}' 不存在")
        provider = self.provider_repository.get(provider_id)
        if provider is None:
            raise BusinessError(ErrorCode.PROVIDER_NOT_FOUND, f"Provider '{provider_id}' 不存在")
        return provider

    def _to_provider_item_from_entity(
        self,
        provider: LlmProviderConfig,
        setting: LlmGlobalSetting,
    ) -> ProviderItem:
        return ProviderItem(
            id=provider.id,
            baseUrl=provider.base_url,
            maskedApiKey=self._mask_api_key(self._decrypt_api_key(provider)),
            model=provider.model,
            embeddingModel=provider.embedding_model,
            embeddingDimensions=self._resolve_database_embedding_dimensions(provider),
            supportsEmbedding=provider.supports_embedding,
            temperature=provider.temperature,
            defaultChatProvider=provider.id == setting.default_chat_provider_id,
            defaultEmbeddingProvider=provider.id == setting.default_embedding_provider_id,
        )

    def _get_database_runtime_config(
        self,
        provider_id: str | None,
        *,
        require_api_key: bool,
    ) -> ProviderRuntimeConfig:
        resolved_provider_id = provider_id or self._get_global_setting_or_throw().default_chat_provider_id
        provider = self._get_provider_entity_or_throw(resolved_provider_id)
        api_key = self._decrypt_api_key(provider)
        if require_api_key and not api_key:
            raise BusinessError(
                ErrorCode.AI_SERVICE_UNAVAILABLE,
                f"Provider '{resolved_provider_id}' 未配置 apiKey，无法调用 AI 服务",
            )
        return ProviderRuntimeConfig(
            id=provider.id,
            base_url=provider.base_url,
            api_key=api_key,
            model=provider.model,
            embedding_model=provider.embedding_model,
            embedding_dimensions=self._resolve_database_embedding_dimensions(provider),
            supports_embedding=provider.supports_embedding,
            temperature=provider.temperature,
        )

    def _resolve_database_embedding_dimensions(self, provider: LlmProviderConfig) -> int:
        app_ai = self._app_ai()
        return self._int_value(
            provider.embedding_dimensions,
            self._int_value(app_ai.get("embedding-dimensions"), self.DEFAULT_EMBEDDING_DIMENSIONS),
        )

    def _decrypt_api_key(self, provider: LlmProviderConfig) -> str:
        if self.encryption_service is None:
            raise BusinessError(ErrorCode.PROVIDER_CONFIG_READ_FAILED, "Provider API Key 加密服务未初始化")
        return self.encryption_service.decrypt(provider.api_key_nonce, provider.api_key_ciphertext)

    def _trim_or_none(self, value: Any) -> str | None:
        if value is None:
            return None
        normalized = str(value).strip()
        return normalized or None

    def _require_non_blank(self, value: str | None, field_name: str) -> str:
        normalized = self._trim_or_none(value)
        if normalized is None:
            raise BusinessError(ErrorCode.BAD_REQUEST, f"{field_name} 不能为空")
        return normalized

    def _resolve_embedding_dimensions(self, configured_dimensions: int | None) -> int:
        app_ai = self._app_ai()
        return self._int_value(
            configured_dimensions,
            self._int_value(app_ai.get("embedding-dimensions"), self.DEFAULT_EMBEDDING_DIMENSIONS),
        )

    def _validate_embedding_config(
        self,
        provider_id: str,
        supports_embedding: bool,
        embedding_model: str | None,
        embedding_dimensions: int | None,
    ) -> None:
        normalized_model = self._trim_or_none(embedding_model)
        if not supports_embedding:
            return
        if normalized_model is None:
            raise BusinessError(
                ErrorCode.BAD_REQUEST,
                "支持 Embedding 的 Provider 必须填写 embeddingModel",
            )
        if self._looks_like_chat_model(normalized_model):
            recommendation = self.RECOMMENDED_EMBEDDING_MODELS.get(provider_id.lower())
            suffix = (
                f"，推荐填写 {recommendation}"
                if recommendation is not None
                else "，请填写该厂商真实的 Embedding 模型名"
            )
            raise BusinessError(
                ErrorCode.BAD_REQUEST,
                f"Embedding Model 不能填写聊天模型 '{normalized_model}'{suffix}",
            )
        if embedding_dimensions is None or embedding_dimensions <= 0:
            raise BusinessError(ErrorCode.BAD_REQUEST, "向量维度必须为正整数")

    def _looks_like_chat_model(self, model: str) -> bool:
        normalized = model.lower()
        return (
            normalized.startswith("glm-")
            or normalized.startswith("deepseek")
            or normalized.startswith("kimi")
            or normalized.startswith("moonshot")
            or normalized.startswith("qwen")
            or normalized.startswith("ernie")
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
        app = self._config.get("app")
        if not isinstance(app, dict):
            raise BusinessError(ErrorCode.PROVIDER_CONFIG_READ_FAILED, "app 配置不存在")
        ai = app.get("ai")
        if not isinstance(ai, dict):
            raise BusinessError(ErrorCode.PROVIDER_CONFIG_READ_FAILED, "app.ai 配置不存在")
        return ai

    def _qwen_voice_config(self) -> dict[str, Any]:
        app = self._config.get("app")
        voice = app.get("voice-interview") if isinstance(app, dict) else None
        qwen = voice.get("qwen") if isinstance(voice, dict) else None
        return qwen if isinstance(qwen, dict) else {}

    def _mask_api_key(self, api_key: str) -> str:
        if len(api_key) <= 6:
            return "***"
        return f"{api_key[:3]}***{api_key[-3:]}"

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

    def _float_value(self, value: Any, default: float) -> float:
        if value is None or value == "":
            return default
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    def _optional_float_value(self, value: Any) -> float | None:
        if value is None or value == "":
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _bool_value(self, value: Any, default: bool) -> bool:
        parsed = self._optional_bool_value(value)
        return default if parsed is None else parsed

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
