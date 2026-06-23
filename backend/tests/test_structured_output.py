from pydantic import BaseModel
import pytest

from app.ai.structured_output import StructuredOutputInvoker
from app.core.errors import BusinessError


class ExamplePayload(BaseModel):
    name: str
    count: int


def test_structured_output_invoker_parses_json_object() -> None:
    invoker = StructuredOutputInvoker(max_attempts=1)

    result = invoker.invoke(
        call_model=lambda system, user: '{"name":"ok","count":2}',
        system_prompt="system",
        user_prompt="user",
        output_model=ExamplePayload,
        error_prefix="解析失败：",
        log_context="测试",
    )

    assert result == ExamplePayload(name="ok", count=2)


def test_structured_output_invoker_extracts_markdown_json_fence() -> None:
    invoker = StructuredOutputInvoker(max_attempts=1)

    result = invoker.invoke(
        call_model=lambda system, user: '```json\n{"name":"ok","count":3}\n```',
        system_prompt="system",
        user_prompt="user",
        output_model=ExamplePayload,
        error_prefix="解析失败：",
        log_context="测试",
    )

    assert result.count == 3


def test_structured_output_invoker_retries_with_last_error_hint() -> None:
    calls: list[str] = []

    def call_model(system: str, user: str) -> str:
        calls.append(system)
        if len(calls) == 1:
            return '{"name":"bad","count":"not-int"}'
        return '{"name":"ok","count":4}'

    invoker = StructuredOutputInvoker(max_attempts=2)
    result = invoker.invoke(
        call_model=call_model,
        system_prompt="system",
        user_prompt="user",
        output_model=ExamplePayload,
        error_prefix="解析失败：",
        log_context="测试",
    )

    assert result.count == 4
    assert len(calls) == 2
    assert "上次输出解析失败" in calls[1]


def test_structured_output_invoker_raises_business_error_after_retries() -> None:
    invoker = StructuredOutputInvoker(max_attempts=2)

    with pytest.raises(BusinessError) as exc_info:
        invoker.invoke(
            call_model=lambda system, user: '{"name":"bad","count":"not-int"}',
            system_prompt="system",
            user_prompt="user",
            output_model=ExamplePayload,
            error_prefix="解析失败：",
            log_context="测试",
        )

    assert exc_info.value.code == 7003
    assert "解析失败：" in exc_info.value.message
