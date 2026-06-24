from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.health import router as health_router
from app.api.interview import router as interview_router
from app.api.interview_schedule import router as interview_schedule_router
from app.api.knowledge_base import router as knowledge_base_router
from app.api.llm_provider import router as llm_provider_router
from app.api.rag_chat import router as rag_chat_router
from app.api.resume import router as resume_router
from app.api.skills import router as skills_router
from app.api.voice_interview import router as voice_interview_router
from app.api.voice_interview import websocket_router as voice_interview_websocket_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.db.session import dispose_engine
from app.services.llm_provider_runtime import bootstrap_llm_providers_if_enabled


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    bootstrap_llm_providers_if_enabled(app.state.settings)
    try:
        yield
    finally:
        dispose_engine()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = settings

    register_exception_handlers(app)
    app.include_router(health_router, prefix=settings.api_prefix)
    app.include_router(interview_router, prefix=settings.api_prefix)
    app.include_router(interview_schedule_router, prefix=settings.api_prefix)
    app.include_router(knowledge_base_router, prefix=settings.api_prefix)
    app.include_router(llm_provider_router, prefix=settings.api_prefix)
    app.include_router(rag_chat_router, prefix=settings.api_prefix)
    app.include_router(resume_router, prefix=settings.api_prefix)
    app.include_router(skills_router, prefix=settings.api_prefix)
    app.include_router(voice_interview_router, prefix=settings.api_prefix)
    app.include_router(voice_interview_websocket_router)

    return app


app = create_app()
