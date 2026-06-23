from fastapi.testclient import TestClient

from app.main import app
from app.schemas.llm_provider import ProviderConnectivityTestRequest
from app.services.llm_provider_service import LlmProviderService, ProviderRuntimeConfig


client = TestClient(app)


def test_list_providers_reads_java_application_config() -> None:
    response = client.get("/api/llm-provider/list")

    assert response.status_code == 200
    payload = response.json()
    assert payload["code"] == 200

    providers = payload["data"]
    provider_ids = {provider["id"] for provider in providers}
    assert {"dashscope", "lmstudio", "kimi", "deepseek", "glm"}.issubset(provider_ids)

    dashscope = next(provider for provider in providers if provider["id"] == "dashscope")
    assert dashscope["baseUrl"] == "https://dashscope.aliyuncs.com/compatible-mode/v1"
    assert dashscope["maskedApiKey"] == "***"
    assert dashscope["embeddingModel"] == "text-embedding-v3"
    assert dashscope["embeddingDimensions"] == 1024
    assert dashscope["supportsEmbedding"] is True
    assert dashscope["defaultChatProvider"] is True
    assert dashscope["defaultEmbeddingProvider"] is True


def test_get_provider_by_id() -> None:
    response = client.get("/api/llm-provider/lmstudio")

    assert response.status_code == 200
    assert response.json()["code"] == 200
    assert response.json()["data"]["id"] == "lmstudio"
    assert response.json()["data"]["supportsEmbedding"] is False


def test_get_provider_by_invalid_id_returns_provider_error() -> None:
    response = client.get("/api/llm-provider/not-exists")

    assert response.status_code == 200
    assert response.json()["code"] == 11001
    assert response.json()["data"] is None
    assert "not-exists" in response.json()["message"]


def test_get_default_provider() -> None:
    response = client.get("/api/llm-provider/default-provider")

    assert response.status_code == 200
    assert response.json() == {
        "code": 200,
        "message": "success",
        "data": {
            "defaultProvider": "dashscope",
            "defaultEmbeddingProvider": "dashscope",
        },
    }


def test_get_voice_asr_config() -> None:
    response = client.get("/api/llm-provider/voice/asr")

    assert response.status_code == 200
    assert response.json()["code"] == 200
    assert response.json()["data"] == {
        "url": "wss://dashscope.aliyuncs.com/api-ws/v1/realtime",
        "model": "qwen3-asr-flash-realtime",
        "maskedApiKey": "***",
        "language": "zh",
        "format": "pcm",
        "sampleRate": 16000,
        "enableTurnDetection": True,
        "turnDetectionType": "server_vad",
        "turnDetectionThreshold": 0.0,
        "turnDetectionSilenceDurationMs": 2000,
    }


def test_get_voice_tts_config() -> None:
    response = client.get("/api/llm-provider/voice/tts")

    assert response.status_code == 200
    assert response.json()["code"] == 200
    assert response.json()["data"] == {
        "model": "qwen3-tts-flash-realtime",
        "maskedApiKey": "***",
        "voice": "Cherry",
        "format": "pcm",
        "sampleRate": 24000,
        "mode": "commit",
        "languageType": "Chinese",
        "speechRate": 1.0,
        "volume": 60,
    }


def test_create_provider_is_explicitly_deferred() -> None:
    response = client.post(
        "/api/llm-provider",
        json={
            "id": "test-provider",
            "baseUrl": "https://example.com/v1",
            "apiKey": "secret",
            "model": "test-model",
        },
    )

    assert response.status_code == 200
    assert response.json()["code"] == 11005
    assert response.json()["data"] is None
    assert "暂未迁移" in response.json()["message"]


def test_provider_connectivity_test_returns_missing_api_key_result() -> None:
    response = client.post("/api/llm-provider/dashscope/test")

    assert response.status_code == 200
    payload = response.json()
    assert payload["code"] == 200
    assert payload["data"]["success"] is False
    assert payload["data"]["model"] == "qwen3.5-flash"
    assert "apiKey" in payload["data"]["message"]


def test_provider_connectivity_test_uses_runtime_config_with_fake_connector(tmp_path) -> None:
    application_yml = tmp_path / "application.yml"
    application_yml.write_text(
        """
app:
  ai:
    default-provider: test-provider
    providers:
      test-provider:
        base-url: https://example.com/compatible-mode/v1
        api-key: secret
        model: test-model
        temperature: 0.2
""".strip(),
        encoding="utf-8",
    )
    service = LlmProviderService(application_yml)
    captured: list[ProviderRuntimeConfig] = []

    result = service.test_provider("test-provider", lambda config: captured.append(config))

    assert result.success is True
    assert result.message == "连接成功"
    assert result.model == "test-model"
    assert captured[0].id == "test-provider"
    assert captured[0].base_url == "https://example.com/compatible-mode/v1"
    assert captured[0].api_key == "secret"


def test_provider_connectivity_test_uses_temporary_unsaved_config(tmp_path) -> None:
    application_yml = tmp_path / "application.yml"
    application_yml.write_text(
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
    service = LlmProviderService(application_yml)
    captured: list[ProviderRuntimeConfig] = []

    result = service.test_provider_config(
        ProviderConnectivityTestRequest(
            id="new-provider",
            baseUrl=" https://new.example.com ",
            apiKey=" new-secret ",
            model=" new-model ",
            temperature=0.4,
        ),
        lambda config: captured.append(config),
    )

    assert result.success is True
    assert result.message == "连接成功"
    assert result.model == "new-model"
    assert captured[0].id == "new-provider"
    assert captured[0].base_url == "https://new.example.com"
    assert captured[0].api_key == "new-secret"
    assert captured[0].model == "new-model"
    assert captured[0].temperature == 0.4


def test_provider_connectivity_test_form_can_override_saved_provider_without_new_api_key(tmp_path) -> None:
    application_yml = tmp_path / "application.yml"
    application_yml.write_text(
        """
app:
  ai:
    default-provider: test-provider
    providers:
      test-provider:
        base-url: https://saved.example.com/v1
        api-key: saved-secret
        model: saved-model
        temperature: 0.2
""".strip(),
        encoding="utf-8",
    )
    service = LlmProviderService(application_yml)
    captured: list[ProviderRuntimeConfig] = []

    result = service.test_provider_config(
        ProviderConnectivityTestRequest(
            id="test-provider",
            baseUrl="https://override.example.com",
            model="override-model",
        ),
        lambda config: captured.append(config),
    )

    assert result.success is True
    assert captured[0].id == "test-provider"
    assert captured[0].base_url == "https://override.example.com"
    assert captured[0].api_key == "saved-secret"
    assert captured[0].model == "override-model"
    assert captured[0].temperature == 0.2


def test_provider_config_connectivity_endpoint_returns_validation_result_without_network() -> None:
    response = client.post("/api/llm-provider/test", json={"model": "test-model"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["code"] == 200
    assert payload["data"] == {
        "success": False,
        "message": "连接失败: 未配置 baseUrl",
        "model": "test-model",
    }
