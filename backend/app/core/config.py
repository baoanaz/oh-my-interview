import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "interview-guide-python-backend"
    api_prefix: str = "/api"
    server_port: int = 8080
    skills_root: Path | None = None
    knowledge_base_storage_root: Path | None = None
    knowledge_base_vector_dimensions: int = 1024
    knowledge_base_query_system_prompt_template: str = "knowledgebase-query-system.st"
    knowledge_base_query_user_prompt_template: str = "knowledgebase-query-user.st"
    knowledge_base_query_rewrite_prompt_template: str = "knowledgebase-query-rewrite.st"
    rag_rewrite_enabled: bool = True
    rag_history_enabled: bool = True
    rag_history_max_messages: int = 10
    rag_search_short_query_length: int = 4
    rag_search_topk_short: int = 20
    rag_search_topk_medium: int = 12
    rag_search_topk_long: int = 8
    rag_search_min_score_short: float = 0.25
    rag_search_min_score_default: float = 0.28
    resume_analysis_system_prompt_template: str = "resume-analysis-system.st"
    resume_analysis_user_prompt_template: str = "resume-analysis-user.st"
    resume_storage_root: Path | None = None
    database_url: str = "postgresql+psycopg://postgres:password@localhost:5432/interview_guide"
    database_echo: bool = False
    database_pool_pre_ping: bool = True
    llm_provider_db_enabled: bool = False
    llm_provider_bootstrap_enabled: bool = True
    llm_provider_api_key_encryption_key: str | None = None
    llm_provider_require_encryption_key: bool = True
    llm_provider_allow_fallback_encryption_key: bool = False

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="INTERVIEW_",
        extra="ignore",
    )

    def resolved_skills_root(self) -> Path:
        if self.skills_root is not None:
            return self.skills_root
        return self.repo_root() / "app" / "src" / "main" / "resources" / "skills"

    def resolved_application_yml(self) -> Path:
        return self.repo_root() / "app" / "src" / "main" / "resources" / "application.yml"

    def resolved_prompts_root(self) -> Path:
        return self.repo_root() / "app" / "src" / "main" / "resources" / "prompts"

    def resolved_knowledge_base_storage_root(self) -> Path:
        if self.knowledge_base_storage_root is not None:
            return self.knowledge_base_storage_root
        return self.repo_root() / "backend" / "data" / "knowledgebase"

    def resolved_resume_storage_root(self) -> Path:
        if self.resume_storage_root is not None:
            return self.resume_storage_root
        return self.repo_root() / "backend" / "data" / "resumes"

    def resolved_llm_provider_api_key_encryption_key(self) -> str | None:
        return os.environ.get("APP_AI_CONFIG_ENCRYPTION_KEY") or self.llm_provider_api_key_encryption_key

    def resolved_llm_provider_require_encryption_key(self) -> bool:
        return self._env_bool(
            "APP_AI_CONFIG_REQUIRE_ENCRYPTION_KEY",
            self.llm_provider_require_encryption_key,
        )

    def resolved_llm_provider_allow_fallback_encryption_key(self) -> bool:
        return self._env_bool(
            "APP_AI_CONFIG_ALLOW_FALLBACK_ENCRYPTION_KEY",
            self.llm_provider_allow_fallback_encryption_key,
        )

    def repo_root(self) -> Path:
        return Path(__file__).resolve().parents[3]

    def _env_bool(self, name: str, default: bool) -> bool:
        raw_value = os.environ.get(name)
        if raw_value is None or raw_value == "":
            return default
        return raw_value.strip().lower() in {"true", "1", "yes", "y"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
