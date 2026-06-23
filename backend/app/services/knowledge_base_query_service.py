from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
import json
import logging

from app.ai.openai_compatible import OpenAICompatibleChatClient
from app.core.config import Settings, get_settings
from app.core.errors import BusinessError, ErrorCode
from app.core.prompt_security import ANTI_INJECTION_INSTRUCTION, PromptSanitizer
from app.repositories.knowledge_base_repository import KnowledgeBaseRepository
from app.repositories.knowledge_base_vector_repository import VectorSearchResult
from app.schemas.knowledge_base import QueryRequest, QueryResponse
from app.services.llm_provider_service import ProviderRuntimeConfig
from app.services.prompt_template_service import PromptTemplateService


logger = logging.getLogger(__name__)

NO_RESULT_RESPONSE = "抱歉，在选定的知识库中未检索到相关信息。请换一个更具体的关键词或补充上下文后再试。"

STREAM_PROBE_CHARS = 120
MAX_REWRITE_HISTORY_CHAR = 200
STREAM_ERROR_MESSAGE = "【错误】知识库查询失败：AI服务暂时不可用，请稍后重试。"


@dataclass(frozen=True)
class SearchParams:
    top_k: int
    min_score: float


class KnowledgeBaseQueryService:
    def __init__(
        self,
        repository: KnowledgeBaseRepository,
        *,
        vector_search: Callable[[str, Sequence[int], int, float], list[VectorSearchResult]],
        runtime_config_provider: Callable[[], ProviderRuntimeConfig],
        chat_client: OpenAICompatibleChatClient | None = None,
        prompt_template_service: PromptTemplateService | None = None,
        prompt_sanitizer: PromptSanitizer | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.repository = repository
        self.vector_search = vector_search
        self.runtime_config_provider = runtime_config_provider
        self.chat_client = chat_client or OpenAICompatibleChatClient()
        self.prompt_template_service = prompt_template_service or PromptTemplateService()
        self.prompt_sanitizer = prompt_sanitizer or PromptSanitizer()
        self.settings = settings or get_settings()

    def query_knowledge_base(self, request: QueryRequest) -> QueryResponse:
        query_context = self.build_query_context(request.knowledgeBaseIds, request.question, [])
        return self._query_with_context(query_context)

    def query_knowledge_base_stream(
        self,
        request: QueryRequest,
        history: Sequence[str] | None = None,
    ) -> Iterator[str]:
        query_context = self.build_query_context(
            request.knowledgeBaseIds,
            request.question,
            history or [],
        )
        return self._stream_with_context(query_context)

    def build_query_context(
        self,
        knowledge_base_ids: Sequence[int],
        question: str,
        history: Sequence[str],
    ) -> "QueryContext":
        unique_ids = self._unique_ids(knowledge_base_ids)
        self._validate_knowledge_bases(unique_ids)
        question_text = question.strip()
        knowledge_base_names = "、".join(self.repository.list_names_by_ids(unique_ids))
        return QueryContext(
            knowledge_base_ids=unique_ids,
            knowledge_base_names=knowledge_base_names,
            question=question_text,
            history=list(history),
        )

    def _query_with_context(self, query_context: "QueryContext") -> QueryResponse:
        if not query_context.question:
            return QueryResponse(
                answer=NO_RESULT_RESPONSE,
                knowledgeBaseId=query_context.knowledge_base_ids[0],
                knowledgeBaseName=query_context.knowledge_base_names,
            )

        self.repository.increment_question_counts(query_context.knowledge_base_ids)
        relevant_docs = self._retrieve_relevant_docs(query_context)
        if not relevant_docs:
            return QueryResponse(
                answer=NO_RESULT_RESPONSE,
                knowledgeBaseId=query_context.knowledge_base_ids[0],
                knowledgeBaseName=query_context.knowledge_base_names,
            )

        context = "\n\n---\n\n".join(item.content for item in relevant_docs)
        answer = self._answer_from_context(context, query_context.question, query_context.history)
        return QueryResponse(
            answer=answer,
            knowledgeBaseId=query_context.knowledge_base_ids[0],
            knowledgeBaseName=query_context.knowledge_base_names,
        )

    def _stream_with_context(self, query_context: "QueryContext") -> Iterator[str]:
        if not query_context.question:
            yield NO_RESULT_RESPONSE
            yield "[DONE]"
            return

        self.repository.increment_question_counts(query_context.knowledge_base_ids)
        relevant_docs = self._retrieve_relevant_docs(query_context)
        if not relevant_docs:
            yield NO_RESULT_RESPONSE
            yield "[DONE]"
            return

        context = "\n\n---\n\n".join(item.content for item in relevant_docs)
        system_prompt = self._build_system_prompt()
        user_prompt = self._build_user_prompt(context, query_context.question, query_context.history)
        runtime_config = self.runtime_config_provider()

        probe_buffer = ""
        passthrough = False
        try:
            for chunk in self.chat_client.stream_chat(
                runtime_config,
                system_prompt,
                user_prompt,
            ):
                if passthrough:
                    yield chunk
                    continue

                probe_buffer += chunk
                if self._is_no_result_like(probe_buffer):
                    yield NO_RESULT_RESPONSE
                    yield "[DONE]"
                    return
                if len(probe_buffer) >= STREAM_PROBE_CHARS:
                    passthrough = True
                    yield probe_buffer
                    probe_buffer = ""

            if probe_buffer:
                if self._is_no_result_like(probe_buffer):
                    yield NO_RESULT_RESPONSE
                else:
                    yield probe_buffer
        except Exception as exc:
            logger.error(
                "流式输出失败: kbIds=%s, error=%s",
                query_context.knowledge_base_ids, exc, exc_info=True,
            )
            yield STREAM_ERROR_MESSAGE

        yield "[DONE]"

    def _answer_from_context(
        self,
        context: str,
        question: str,
        history: Sequence[str],
    ) -> str:
        system_prompt = self._build_system_prompt()
        sanitized_context = self.prompt_sanitizer.sanitize(context) or ""
        user_prompt = self._build_user_prompt(sanitized_context, question, history)
        runtime_config = self.runtime_config_provider()
        answer = self.chat_client.chat(
            runtime_config,
            system_prompt,
            user_prompt,
        )
        return self._normalize_answer(answer)

    def _build_system_prompt(self) -> str:
        return (
            self.prompt_template_service.render(
                self.settings.knowledge_base_query_system_prompt_template,
                {},
            )
            + ANTI_INJECTION_INSTRUCTION
        )

    def _build_user_prompt(self, context: str, question: str, history: Sequence[str]) -> str:
        history_text = self._format_history(history)
        sanitized_context = self.prompt_sanitizer.wrap_with_delimiters("context", context)
        sanitized_question = self.prompt_sanitizer.wrap_with_delimiters("question", question)
        return self.prompt_template_service.render(
            self.settings.knowledge_base_query_user_prompt_template,
            {
                "context": sanitized_context,
                "question": sanitized_question,
                "history": history_text,
            },
        )

    def _resolve_search_params(self, question: str) -> SearchParams:
        compact_length = len("".join(question.split()))
        if compact_length <= self.settings.rag_search_short_query_length:
            return SearchParams(
                top_k=self.settings.rag_search_topk_short,
                min_score=self.settings.rag_search_min_score_short,
            )
        if compact_length <= 12:
            return SearchParams(
                top_k=self.settings.rag_search_topk_medium,
                min_score=self.settings.rag_search_min_score_default,
            )
        return SearchParams(
            top_k=self.settings.rag_search_topk_long,
            min_score=self.settings.rag_search_min_score_default,
        )

    def _normalize_answer(self, answer: str | None) -> str:
        if answer is None or not answer.strip():
            return NO_RESULT_RESPONSE
        normalized = answer.strip()
        if self._is_no_result_like(normalized):
            return NO_RESULT_RESPONSE
        return normalized

    @staticmethod
    def _is_no_result_like(text: str) -> bool:
        return any(
            marker in text
            for marker in (
                "没有找到相关信息",
                "未检索到相关信息",
                "信息不足",
                "超出知识库范围",
                "无法根据提供内容回答",
            )
        )

    @staticmethod
    def _unique_ids(knowledge_base_ids: Sequence[int]) -> list[int]:
        result: list[int] = []
        seen: set[int] = set()
        for knowledge_base_id in knowledge_base_ids:
            if knowledge_base_id in seen:
                continue
            result.append(knowledge_base_id)
            seen.add(knowledge_base_id)
        return result

    def _validate_knowledge_bases(self, knowledge_base_ids: Sequence[int]) -> None:
        entities = self.repository.list_by_ids(knowledge_base_ids)
        entity_ids = {entity.id for entity in entities}
        for knowledge_base_id in knowledge_base_ids:
            if knowledge_base_id not in entity_ids:
                raise BusinessError(
                    ErrorCode.KNOWLEDGE_BASE_NOT_FOUND,
                    f"知识库不存在: {knowledge_base_id}",
                )

    def _retrieve_relevant_docs(self, query_context: "QueryContext") -> list[VectorSearchResult]:
        candidates = self._build_candidate_queries(query_context.question, query_context.history)
        search_params = self._resolve_search_params(query_context.question)
        for candidate_query in candidates:
            if not candidate_query.strip():
                continue
            docs = self.vector_search(
                candidate_query,
                query_context.knowledge_base_ids,
                search_params.top_k,
                search_params.min_score,
            )
            if docs:
                return docs
        return []

    def _build_candidate_queries(self, question: str, history: Sequence[str]) -> list[str]:
        candidates: list[str] = []
        rewritten = self._rewrite_question(question, history)
        for candidate in (rewritten, question):
            normalized = candidate.strip()
            if normalized and normalized not in candidates:
                candidates.append(normalized)
        return candidates

    def _rewrite_question(self, question: str, history: Sequence[str]) -> str:
        if not self.settings.rag_rewrite_enabled or not question.strip():
            return question
        try:
            rewrite_prompt = self.prompt_template_service.render(
                self.settings.knowledge_base_query_rewrite_prompt_template,
                {
                    "question": question,
                    "history": self._format_history_for_rewrite(history),
                },
            )
            runtime_config = self.runtime_config_provider()
            rewritten = self.chat_client.chat(
                runtime_config,
                "你是一个检索查询改写助手。",
                rewrite_prompt,
            )
            normalized = rewritten.strip() if rewritten and rewritten.strip() else ""
            if normalized:
                logger.info(
                    "Query rewrite: origin='%s', rewritten='%s', historySize=%d",
                    question, normalized, len(history),
                )
                return normalized
            return question
        except Exception as exc:
            logger.warning("Query rewrite 失败，使用原问题继续检索: %s", exc)
            return question

    def _format_history(self, history: Sequence[str]) -> str:
        if not self.settings.rag_history_enabled or not history:
            return ""
        recent = history[-self.settings.rag_history_max_messages:]
        formatted_lines: list[str] = []
        for message in recent:
            parsed = self._parse_history_message(message)
            if parsed:
                role, content = parsed
                if role == "助手" and len(content) > MAX_REWRITE_HISTORY_CHAR:
                    content = content[:MAX_REWRITE_HISTORY_CHAR] + "..."
                formatted_lines.append(f"{role}: {content}")
            else:
                truncated = message[:MAX_REWRITE_HISTORY_CHAR]
                formatted_lines.append(truncated)
        return "\n".join(formatted_lines)

    def _format_history_for_rewrite(self, history: Sequence[str]) -> str:
        """格式化历史消息用于 rewrite prompt，带角色前缀和截断。"""
        if not history:
            return ""
        recent = history[-self.settings.rag_history_max_messages:]
        lines: list[str] = []
        for message in recent:
            parsed = self._parse_history_message(message)
            if parsed:
                role, content = parsed
                if role == "助手" and len(content) > MAX_REWRITE_HISTORY_CHAR:
                    content = content[:MAX_REWRITE_HISTORY_CHAR] + "..."
                lines.append(f"{role}: {content}")
            else:
                truncated = message[:MAX_REWRITE_HISTORY_CHAR]
                lines.append(truncated)
        return "\n".join(lines).strip()

    @staticmethod
    def _parse_history_message(message: str) -> tuple[str, str] | None:
        """解析 JSON 格式的历史消息 {"role": "user"|"assistant", "content": "..."}。"""
        if not message.startswith("{"):
            return None
        try:
            data = json.loads(message)
            role_raw = data.get("role", "")
            content = data.get("content", "")
            if not isinstance(content, str):
                return None
            if role_raw == "user":
                return ("用户", content)
            if role_raw == "assistant":
                return ("助手", content)
            return None
        except (json.JSONDecodeError, AttributeError):
            return None


@dataclass(frozen=True)
class QueryContext:
    knowledge_base_ids: list[int]
    knowledge_base_names: str
    question: str
    history: list[str]
