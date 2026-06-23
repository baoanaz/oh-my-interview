"""Repository boundary for later database migration."""
from app.repositories.knowledge_base_repository import KnowledgeBaseRepository
from app.repositories.llm_provider_repository import (
    LlmGlobalSettingRepository,
    LlmProviderRepository,
)

__all__ = [
    "KnowledgeBaseRepository",
    "LlmGlobalSettingRepository",
    "LlmProviderRepository",
]
