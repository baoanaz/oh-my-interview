import httpx
import pytest

from app.ai.openai_compatible import OpenAICompatibleChatClient, OpenAICompatibleEmbeddingClient
from app.core.errors import BusinessError
from app.services.llm_provider_service import ProviderRuntimeConfig


def test_resolve_versioned_base_url_adds_v1_when_missing() -> None:
    assert (
        OpenAICompatibleChatClient.resolve_versioned_base_url("https://example.com/")
        == "https://example.com/v1"
    )
    assert (
        OpenAICompatibleChatClient.resolve_versioned_base_url("https://example.com/v1")
        == "https://example.com/v1"
    )


def test_chat_posts_openai_compatible_payload_and_returns_message_content() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '{"categories":[]}',
                        }
                    }
                ]
            },
        )

    client = OpenAICompatibleChatClient(
        http_client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    runtime_config = ProviderRuntimeConfig(
        id="test",
        base_url="https://example.com",
        api_key="secret",
        model="model-a",
        embedding_model=None,
        embedding_dimensions=1024,
        supports_embedding=False,
        temperature=0.3,
    )

    content = client.chat(runtime_config, "system prompt", "user prompt")

    assert content == '{"categories":[]}'
    assert str(requests[0].url) == "https://example.com/v1/chat/completions"
    assert requests[0].headers["authorization"] == "Bearer secret"
    assert requests[0].headers["content-type"] == "application/json"
    assert b'"model":"model-a"' in requests[0].content
    assert b'"temperature":0.3' in requests[0].content


def test_embedding_posts_openai_compatible_payload_and_returns_vectors() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "data": [
                    {"index": 1, "embedding": [0.3, 0.4]},
                    {"index": 0, "embedding": [0.1, 0.2]},
                ]
            },
        )

    client = OpenAICompatibleEmbeddingClient(
        http_client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    runtime_config = ProviderRuntimeConfig(
        id="dashscope",
        base_url="https://example.com",
        api_key="secret",
        model="chat-model",
        embedding_model="text-embedding-v3",
        embedding_dimensions=1024,
        supports_embedding=True,
        temperature=None,
    )

    embeddings = client.embed_documents(runtime_config, ["first", "second"])

    assert embeddings == [[0.1, 0.2], [0.3, 0.4]]
    assert str(requests[0].url) == "https://example.com/v1/embeddings"
    assert requests[0].headers["authorization"] == "Bearer secret"
    assert b'"model":"text-embedding-v3"' in requests[0].content
    assert b'"input":["first","second"]' in requests[0].content
    assert b'"dimensions":1024' in requests[0].content


def test_embedding_rejects_provider_without_embedding_model() -> None:
    client = OpenAICompatibleEmbeddingClient(
        http_client=httpx.Client(
            transport=httpx.MockTransport(lambda request: httpx.Response(200, json={}))
        )
    )
    runtime_config = ProviderRuntimeConfig(
        id="chat-only",
        base_url="https://example.com",
        api_key="secret",
        model="chat-model",
        embedding_model=None,
        embedding_dimensions=1024,
        supports_embedding=False,
        temperature=None,
    )

    with pytest.raises(BusinessError) as exc_info:
        client.embed_documents(runtime_config, ["first"])

    assert exc_info.value.code == 11004


def test_connectivity_posts_minimal_chat_completion_request() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "OK"}}]},
        )

    client = OpenAICompatibleChatClient(
        http_client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    runtime_config = ProviderRuntimeConfig(
        id="test",
        base_url="https://example.com",
        api_key="secret",
        model="model-a",
        embedding_model=None,
        embedding_dimensions=1024,
        supports_embedding=False,
        temperature=None,
    )

    client.test_connectivity(runtime_config)

    assert str(requests[0].url) == "https://example.com/chat/completions"
    assert b'"max_tokens":1' in requests[0].content
    assert b'"Reply with OK only."' in requests[0].content


def test_connectivity_falls_back_to_v1_when_base_url_has_no_version() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if str(request.url) == "https://example.com/chat/completions":
            return httpx.Response(404, text='{"error":"not found"}')
        return httpx.Response(200, text="OK")

    client = OpenAICompatibleChatClient(
        http_client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    runtime_config = ProviderRuntimeConfig(
        id="test",
        base_url="https://example.com",
        api_key="secret",
        model="model-a",
        embedding_model=None,
        embedding_dimensions=1024,
        supports_embedding=False,
        temperature=0.9,
    )

    client.test_connectivity(runtime_config)

    assert [str(request.url) for request in requests] == [
        "https://example.com/chat/completions",
        "https://example.com/v1/chat/completions",
    ]
    assert b'"temperature"' not in requests[0].content


def test_connectivity_does_not_append_v1_when_base_url_already_has_version() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, text="OK")

    client = OpenAICompatibleChatClient(
        http_client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    runtime_config = ProviderRuntimeConfig(
        id="glm",
        base_url="https://open.bigmodel.cn/api/coding/paas/v4",
        api_key="secret",
        model="glm-5",
        embedding_model=None,
        embedding_dimensions=1024,
        supports_embedding=False,
        temperature=None,
    )

    client.test_connectivity(runtime_config)

    assert [str(request.url) for request in requests] == [
        "https://open.bigmodel.cn/api/coding/paas/v4/chat/completions",
    ]


def test_connectivity_reports_last_failure_with_url_and_response_body() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="  invalid\napi key  ")

    client = OpenAICompatibleChatClient(
        http_client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    runtime_config = ProviderRuntimeConfig(
        id="test",
        base_url="https://example.com",
        api_key="secret",
        model="model-a",
        embedding_model=None,
        embedding_dimensions=1024,
        supports_embedding=False,
        temperature=None,
    )

    with pytest.raises(BusinessError) as exc_info:
        client.test_connectivity(runtime_config)

    assert exc_info.value.code == 11006
    assert "HTTP 401 on https://example.com/v1/chat/completions" in exc_info.value.message
    assert "body=invalid api key" in exc_info.value.message


def test_chat_raises_business_error_for_invalid_response_shape() -> None:
    client = OpenAICompatibleChatClient(
        http_client=httpx.Client(
            transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"choices": []}))
        )
    )
    runtime_config = ProviderRuntimeConfig(
        id="test",
        base_url="https://example.com",
        api_key="secret",
        model="model-a",
        embedding_model=None,
        embedding_dimensions=1024,
        supports_embedding=False,
        temperature=None,
    )

    with pytest.raises(BusinessError) as exc_info:
        client.chat(runtime_config, "system", "user")

    assert exc_info.value.code == 7003


def test_chat_raises_business_error_for_non_json_response() -> None:
    client = OpenAICompatibleChatClient(
        http_client=httpx.Client(
            transport=httpx.MockTransport(lambda request: httpx.Response(200, text="not-json"))
        )
    )
    runtime_config = ProviderRuntimeConfig(
        id="test",
        base_url="https://example.com",
        api_key="secret",
        model="model-a",
        embedding_model=None,
        embedding_dimensions=1024,
        supports_embedding=False,
        temperature=None,
    )

    with pytest.raises(BusinessError) as exc_info:
        client.chat(runtime_config, "system", "user")

    assert exc_info.value.code == 7003
