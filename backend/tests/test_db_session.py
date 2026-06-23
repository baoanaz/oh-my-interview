import pytest

from app.db.base import Base
from app.db.session import build_engine, build_session_factory, session_scope
from app.models.llm_provider import LlmProviderConfig


def make_provider(provider_id: str) -> LlmProviderConfig:
    return LlmProviderConfig(
        id=provider_id,
        base_url=f"https://{provider_id}.example.com/v1",
        api_key_ciphertext="ciphertext",
        api_key_nonce="nonce",
        model=f"{provider_id}-model",
        supports_embedding=False,
        enabled=True,
        builtin=False,
    )


def test_session_scope_commits_successful_unit_of_work() -> None:
    engine = build_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = build_session_factory(engine)

    with session_scope(session_factory) as session:
        session.add(make_provider("committed"))

    with session_factory() as session:
        provider = session.get(LlmProviderConfig, "committed")
        assert provider is not None
        assert provider.model == "committed-model"

    engine.dispose()


def test_session_scope_rolls_back_failed_unit_of_work() -> None:
    engine = build_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = build_session_factory(engine)

    with pytest.raises(RuntimeError, match="boom"):
        with session_scope(session_factory) as session:
            session.add(make_provider("rolled-back"))
            raise RuntimeError("boom")

    with session_factory() as session:
        assert session.get(LlmProviderConfig, "rolled-back") is None

    engine.dispose()
