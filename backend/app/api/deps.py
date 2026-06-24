from collections.abc import Iterator

from fastapi import Depends

from app.ai.openai_compatible import OpenAICompatibleChatClient, OpenAICompatibleEmbeddingClient
from app.core.config import Settings, get_settings
from app.db.session import SessionLocal, session_scope
from app.infrastructure.file_services import LocalFileStorageService
from app.repositories.knowledge_base_repository import KnowledgeBaseRepository
from app.repositories.knowledge_base_vector_repository import KnowledgeBaseVectorRepository
from app.repositories.interview_repository import (
    InterviewAnswerRepository,
    InterviewSessionRepository,
)
from app.repositories.interview_schedule_repository import InterviewScheduleRepository
from app.repositories.rag_chat_repository import RagChatMessageRepository, RagChatSessionRepository
from app.repositories.resume_repository import ResumeAnalysisRepository, ResumeRepository
from app.repositories.voice_interview_repository import (
    VoiceInterviewEvaluationRepository,
    VoiceInterviewMessageRepository,
    VoiceInterviewSessionRepository,
)
from app.services.interview_session_service import InterviewSessionService
from app.services.interview_schedule_service import InterviewScheduleService
from app.services.knowledge_base_query_service import KnowledgeBaseQueryService
from app.services.knowledge_base_service import KnowledgeBaseService
from app.services.knowledge_base_vector_service import KnowledgeBaseVectorService
from app.services.llm_provider_runtime import build_llm_provider_service
from app.services.llm_provider_service import LlmProviderService
from app.services.rag_chat_session_service import RagChatSessionService
from app.services.resume_service import ResumeService
from app.services.skill_service import SkillService
from app.services.voice_interview_service import VoiceInterviewService


def get_llm_provider_service(
    settings: Settings = Depends(get_settings),
) -> Iterator[LlmProviderService]:
    if not settings.llm_provider_db_enabled:
        yield build_llm_provider_service(settings)
        return

    with session_scope(SessionLocal) as session:
        yield build_llm_provider_service(settings, session)


def get_knowledge_base_service(
    settings: Settings = Depends(get_settings),
) -> Iterator[KnowledgeBaseService]:
    with session_scope(SessionLocal) as session:
        embedding_client = OpenAICompatibleEmbeddingClient()
        chat_client = OpenAICompatibleChatClient()
        llm_provider_service = build_llm_provider_service(
            settings,
            session if settings.llm_provider_db_enabled else None,
        )
        vectorization_service = KnowledgeBaseVectorService(
            KnowledgeBaseVectorRepository(session),
            embedding_client=embedding_client,
            runtime_config_provider=lambda: _default_embedding_runtime_config(
                llm_provider_service
            ),
        )
        try:
            yield KnowledgeBaseService(
                KnowledgeBaseRepository(session),
                storage_service=LocalFileStorageService(
                    settings.resolved_knowledge_base_storage_root()
                ),
                vectorization_service=vectorization_service,
                query_service=KnowledgeBaseQueryService(
                    KnowledgeBaseRepository(session),
                    vector_search=lambda query, knowledge_base_ids, top_k, min_score: (
                        vectorization_service.similarity_search(
                            query=query,
                            knowledge_base_ids=knowledge_base_ids,
                            top_k=top_k,
                            min_score=min_score,
                        )
                    ),
                    runtime_config_provider=lambda: _default_chat_runtime_config(
                        llm_provider_service
                    ),
                    chat_client=chat_client,
                    settings=settings,
                ),
            )
        finally:
            chat_client.close()
            embedding_client.close()


def _default_embedding_runtime_config(llm_provider_service: LlmProviderService):
    default_provider = llm_provider_service.get_default_provider()
    return llm_provider_service.get_runtime_config(
        default_provider.defaultEmbeddingProvider,
        require_api_key=True,
    )


def _default_chat_runtime_config(llm_provider_service: LlmProviderService):
    default_provider = llm_provider_service.get_default_provider()
    return llm_provider_service.get_runtime_config(
        default_provider.defaultProvider,
        require_api_key=True,
    )


def get_rag_chat_session_service(
    settings: Settings = Depends(get_settings),
) -> Iterator[RagChatSessionService]:
    with session_scope(SessionLocal) as session:
        embedding_client = OpenAICompatibleEmbeddingClient()
        chat_client = OpenAICompatibleChatClient()
        llm_provider_service = build_llm_provider_service(
            settings,
            session if settings.llm_provider_db_enabled else None,
        )
        kb_repository = KnowledgeBaseRepository(session)
        vectorization_service = KnowledgeBaseVectorService(
            KnowledgeBaseVectorRepository(session),
            embedding_client=embedding_client,
            runtime_config_provider=lambda: _default_embedding_runtime_config(
                llm_provider_service
            ),
        )
        query_service = KnowledgeBaseQueryService(
            kb_repository,
            vector_search=lambda query, knowledge_base_ids, top_k, min_score: (
                vectorization_service.similarity_search(
                    query=query,
                    knowledge_base_ids=knowledge_base_ids,
                    top_k=top_k,
                    min_score=min_score,
                )
            ),
            runtime_config_provider=lambda: _default_chat_runtime_config(
                llm_provider_service
            ),
            chat_client=chat_client,
            settings=settings,
        )
        try:
            yield RagChatSessionService(
                RagChatSessionRepository(session),
                RagChatMessageRepository(session),
                kb_repository,
                query_service,
            )
        finally:
            chat_client.close()
            embedding_client.close()


def get_resume_service(
    settings: Settings = Depends(get_settings),
) -> Iterator[ResumeService]:
    with session_scope(SessionLocal) as session:
        chat_client = OpenAICompatibleChatClient()
        llm_provider_service = build_llm_provider_service(
            settings,
            session if settings.llm_provider_db_enabled else None,
        )
        try:
            yield ResumeService(
                ResumeRepository(session),
                ResumeAnalysisRepository(session),
                storage_service=LocalFileStorageService(
                    settings.resolved_resume_storage_root()
                ),
                chat_client=chat_client,
                runtime_config_provider=lambda: _default_chat_runtime_config(
                    llm_provider_service
                ),
                settings=settings,
            )
        finally:
            chat_client.close()


def get_interview_session_service(
    settings: Settings = Depends(get_settings),
) -> Iterator[InterviewSessionService]:
    with session_scope(SessionLocal) as session:
        yield InterviewSessionService(
            InterviewSessionRepository(session),
            InterviewAnswerRepository(session),
            ResumeRepository(session),
            SkillService(settings.resolved_skills_root()),
        )


def get_interview_schedule_service() -> Iterator[InterviewScheduleService]:
    with session_scope(SessionLocal) as session:
        yield InterviewScheduleService(
            InterviewScheduleRepository(session),
        )


def get_voice_interview_service() -> Iterator[VoiceInterviewService]:
    with session_scope(SessionLocal) as session:
        yield VoiceInterviewService(
            VoiceInterviewSessionRepository(session),
            VoiceInterviewMessageRepository(session),
            VoiceInterviewEvaluationRepository(session),
        )
