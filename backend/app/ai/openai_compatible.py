import json
import re
from collections.abc import Iterator

import httpx

from app.core.errors import BusinessError, ErrorCode
from app.services.llm_provider_service import ProviderRuntimeConfig


class OpenAICompatibleChatClient:
    TRAILING_VERSION_PATTERN = re.compile(r"/v\d+[a-zA-Z0-9]*$")
    BODY_ABBREVIATION_LIMIT = 200

    def __init__(
        self,
        http_client: httpx.Client | None = None,
        timeout: float = 60.0,
    ) -> None:
        self._owns_client = http_client is None
        self.http_client = http_client or httpx.Client(timeout=timeout)

    def chat(
        self,
        runtime_config: ProviderRuntimeConfig,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int | None = None,
    ) -> str:
        url = self.chat_completions_url(runtime_config.base_url)
        payload: dict[str, object] = {
            "model": runtime_config.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if runtime_config.temperature is not None:
            payload["temperature"] = runtime_config.temperature
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens

        try:
            response = self.http_client.post(
                url,
                headers={
                    "Authorization": f"Bearer {runtime_config.api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise BusinessError(
                ErrorCode.AI_SERVICE_UNAVAILABLE,
                "AI服务响应超时，请稍后重试",
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise BusinessError(
                ErrorCode.AI_SERVICE_ERROR,
                f"AI服务调用失败: HTTP {exc.response.status_code}",
            ) from exc
        except httpx.HTTPError as exc:
            raise BusinessError(
                ErrorCode.AI_SERVICE_UNAVAILABLE,
                "AI服务暂时不可用，请稍后重试",
            ) from exc

        try:
            data = response.json()
        except ValueError as exc:
            raise BusinessError(
                ErrorCode.AI_SERVICE_ERROR,
                "AI服务响应格式错误",
            ) from exc
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise BusinessError(
                ErrorCode.AI_SERVICE_ERROR,
                "AI服务响应格式错误",
            ) from exc
        if not isinstance(content, str) or not content.strip():
            raise BusinessError(
                ErrorCode.AI_SERVICE_ERROR,
                "AI服务响应内容为空",
            )
        return content

    def stream_chat(
        self,
        runtime_config: ProviderRuntimeConfig,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int | None = None,
    ) -> Iterator[str]:
        url = self.chat_completions_url(runtime_config.base_url)
        payload: dict[str, object] = {
            "model": runtime_config.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": True,
        }
        if runtime_config.temperature is not None:
            payload["temperature"] = runtime_config.temperature
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens

        try:
            with self.http_client.stream(
                "POST",
                url,
                headers={
                    "Authorization": f"Bearer {runtime_config.api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            ) as response:
                response.raise_for_status()
                had_content = False
                for line in response.iter_lines():
                    if not line:
                        continue
                    content = self._parse_stream_line(line)
                    if content is None:
                        continue
                    had_content = True
                    yield content
                if not had_content:
                    raise BusinessError(
                        ErrorCode.AI_SERVICE_ERROR,
                        "AI服务响应内容为空",
                    )
        except httpx.TimeoutException as exc:
            raise BusinessError(
                ErrorCode.AI_SERVICE_UNAVAILABLE,
                "AI服务响应超时，请稍后重试",
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise BusinessError(
                ErrorCode.AI_SERVICE_ERROR,
                f"AI服务调用失败: HTTP {exc.response.status_code}",
            ) from exc
        except httpx.HTTPError as exc:
            raise BusinessError(
                ErrorCode.AI_SERVICE_UNAVAILABLE,
                "AI服务暂时不可用，请稍后重试",
            ) from exc

    def test_connectivity(self, runtime_config: ProviderRuntimeConfig) -> None:
        payload: dict[str, object] = {
            "model": runtime_config.model,
            "messages": [
                {
                    "role": "user",
                    "content": "Reply with OK only.",
                }
            ],
            "max_tokens": 1,
        }
        last_failure_message = "Unknown error"
        for target_url in self.connectivity_test_urls(runtime_config.base_url):
            try:
                response = self.http_client.post(
                    target_url,
                    headers={
                        "Authorization": f"Bearer {runtime_config.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                response.raise_for_status()
                return
            except httpx.HTTPStatusError as exc:
                last_failure_message = (
                    f"HTTP {exc.response.status_code} on {target_url}, "
                    f"body={self.abbreviate_response_body(exc.response.text)}"
                )
            except Exception as exc:
                last_failure_message = (
                    f"{exc.__class__.__name__} on {target_url}: {exc}"
                )
        raise BusinessError(ErrorCode.PROVIDER_TEST_FAILED, last_failure_message)

    @classmethod
    def chat_completions_url(cls, base_url: str) -> str:
        return cls.resolve_versioned_base_url(base_url) + "/chat/completions"

    @classmethod
    def connectivity_test_urls(cls, base_url: str) -> list[str]:
        normalized_base_url = cls.strip_trailing_slashes(base_url)
        candidate_urls = [normalized_base_url + "/chat/completions"]
        if not cls.base_url_contains_version(normalized_base_url):
            candidate_urls.append(normalized_base_url + "/v1/chat/completions")
        return list(dict.fromkeys(candidate_urls))

    @classmethod
    def resolve_versioned_base_url(cls, base_url: str) -> str:
        stripped = cls.strip_trailing_slashes(base_url)
        if cls.base_url_contains_version(stripped):
            return stripped
        return stripped + "/v1"

    @classmethod
    def base_url_contains_version(cls, base_url: str) -> bool:
        if not base_url or not base_url.strip():
            return False
        return cls.TRAILING_VERSION_PATTERN.search(cls.strip_trailing_slashes(base_url.strip())) is not None

    @staticmethod
    def strip_trailing_slashes(value: str | None) -> str:
        if value is None:
            return ""
        return value.strip().rstrip("/")

    @classmethod
    def abbreviate_response_body(cls, text: str | None) -> str:
        if not text:
            return "[no body]"
        normalized = re.sub(r"\s+", " ", text).strip()
        if not normalized:
            return "[no body]"
        if len(normalized) <= cls.BODY_ABBREVIATION_LIMIT:
            return normalized
        return normalized[:cls.BODY_ABBREVIATION_LIMIT] + "..."

    @staticmethod
    def _parse_stream_line(line: str | bytes) -> str | None:
        raw = line.decode() if isinstance(line, bytes) else line
        normalized = raw.strip()
        if not normalized.startswith("data:"):
            return None
        payload = normalized[5:].strip()
        if not payload or payload == "[DONE]":
            return None
        try:
            data = json.loads(payload)
            choices = data.get("choices") or []
            delta = choices[0].get("delta") if choices else None
            content = delta.get("content") if isinstance(delta, dict) else None
        except (json.JSONDecodeError, AttributeError, IndexError, TypeError):
            return None
        if not isinstance(content, str) or not content:
            return None
        return content

    def close(self) -> None:
        if self._owns_client:
            self.http_client.close()


class OpenAICompatibleEmbeddingClient:
    def __init__(
        self,
        http_client: httpx.Client | None = None,
        timeout: float = 60.0,
    ) -> None:
        self._owns_client = http_client is None
        self.http_client = http_client or httpx.Client(timeout=timeout)

    def embed_documents(
        self,
        runtime_config: ProviderRuntimeConfig,
        texts: list[str],
    ) -> list[list[float]]:
        if not texts:
            return []
        if not runtime_config.supports_embedding or not runtime_config.embedding_model:
            raise BusinessError(
                ErrorCode.PROVIDER_CONFIG_READ_FAILED,
                f"Provider '{runtime_config.id}' 未配置可用的 Embedding 模型，无法执行知识库向量化",
            )
        if not runtime_config.api_key:
            raise BusinessError(
                ErrorCode.AI_SERVICE_UNAVAILABLE,
                f"Provider '{runtime_config.id}' 未配置 apiKey，无法调用 AI 服务",
            )

        payload: dict[str, object] = {
            "model": runtime_config.embedding_model,
            "input": texts,
            "dimensions": runtime_config.embedding_dimensions,
        }
        try:
            response = self.http_client.post(
                self.embeddings_url(runtime_config.base_url),
                headers={
                    "Authorization": f"Bearer {runtime_config.api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise BusinessError(
                ErrorCode.AI_SERVICE_UNAVAILABLE,
                "AI服务响应超时，请稍后重试",
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise BusinessError(
                ErrorCode.AI_SERVICE_ERROR,
                f"Embedding 服务调用失败: HTTP {exc.response.status_code}",
            ) from exc
        except httpx.HTTPError as exc:
            raise BusinessError(
                ErrorCode.AI_SERVICE_UNAVAILABLE,
                "Embedding 服务暂时不可用，请稍后重试",
            ) from exc

        try:
            data = response.json()
            rows = data["data"]
        except (KeyError, TypeError, ValueError) as exc:
            raise BusinessError(ErrorCode.AI_SERVICE_ERROR, "Embedding 服务响应格式错误") from exc
        if not isinstance(rows, list) or len(rows) != len(texts):
            raise BusinessError(ErrorCode.AI_SERVICE_ERROR, "Embedding 服务响应数量不匹配")

        try:
            sorted_rows = sorted(rows, key=lambda item: int(item.get("index", 0)))
            return [
                [float(value) for value in item["embedding"]]
                for item in sorted_rows
            ]
        except (KeyError, TypeError, ValueError) as exc:
            raise BusinessError(ErrorCode.AI_SERVICE_ERROR, "Embedding 服务响应格式错误") from exc

    @staticmethod
    def embeddings_url(base_url: str) -> str:
        return OpenAICompatibleChatClient.resolve_versioned_base_url(base_url) + "/embeddings"

    def close(self) -> None:
        if self._owns_client:
            self.http_client.close()
