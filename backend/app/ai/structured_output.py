import json
import re
from collections.abc import Callable
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from app.core.errors import BusinessError, ErrorCode
from app.core.prompt_security import ANTI_INJECTION_INSTRUCTION


T = TypeVar("T", bound=BaseModel)


class StructuredOutputInvoker:
    STRICT_JSON_INSTRUCTION = """
请仅返回可被 JSON 解析器直接解析的 JSON 对象，并严格满足字段结构要求：
1) 不要输出 Markdown 代码块（如 ```json）。
2) 不要输出任何解释文字、前后缀、注释。
3) 所有字符串内引号必须正确转义。
"""

    JSON_FENCE_PATTERN = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)

    def __init__(
        self,
        max_attempts: int = 2,
        include_last_error_in_retry_prompt: bool = True,
        retry_append_strict_json_instruction: bool = True,
        error_message_max_length: int = 300,
    ) -> None:
        self.max_attempts = max(1, max_attempts)
        self.include_last_error_in_retry_prompt = include_last_error_in_retry_prompt
        self.retry_append_strict_json_instruction = retry_append_strict_json_instruction
        self.error_message_max_length = max(20, error_message_max_length)

    def invoke(
        self,
        call_model: Callable[[str, str], str],
        system_prompt: str,
        user_prompt: str,
        output_model: type[T],
        error_prefix: str,
        log_context: str,
        error_code: ErrorCode = ErrorCode.AI_SERVICE_ERROR,
    ) -> T:
        secured_system_prompt = system_prompt + ANTI_INJECTION_INSTRUCTION
        last_error: Exception | None = None

        for attempt in range(1, self.max_attempts + 1):
            attempt_system_prompt = (
                secured_system_prompt
                if attempt == 1
                else self._build_retry_system_prompt(secured_system_prompt, last_error)
            )
            try:
                content = call_model(attempt_system_prompt, user_prompt)
                return self._parse_content(content, output_model)
            except BusinessError:
                raise
            except Exception as exc:
                last_error = exc

        raise BusinessError(
            error_code,
            error_prefix + (str(last_error) if last_error is not None else "unknown"),
        )

    def _parse_content(self, content: str, output_model: type[T]) -> T:
        normalized = self._strip_json_fence(content)
        try:
            return output_model.model_validate_json(normalized)
        except ValidationError:
            raise
        except Exception:
            payload = json.loads(normalized)
            return output_model.model_validate(payload)

    def _strip_json_fence(self, content: str) -> str:
        match = self.JSON_FENCE_PATTERN.match(content)
        if match is not None:
            return match.group(1).strip()
        return content.strip()

    def _build_retry_system_prompt(
        self,
        system_prompt: str,
        last_error: Exception | None,
    ) -> str:
        parts = [system_prompt, ""]
        if self.retry_append_strict_json_instruction:
            parts.append(self.STRICT_JSON_INSTRUCTION)
        parts.append("上次输出解析失败，请仅返回合法 JSON。")
        if self.include_last_error_in_retry_prompt and last_error is not None:
            parts.append("上次失败原因：" + self._sanitize_error_message(str(last_error)))
        return "\n".join(parts)

    def _sanitize_error_message(self, message: str) -> str:
        one_line = message.replace("\n", " ").replace("\r", " ").strip()
        if len(one_line) > self.error_message_max_length:
            return one_line[: self.error_message_max_length] + "..."
        return one_line
