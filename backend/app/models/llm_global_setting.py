from typing import ClassVar

from sqlalchemy import BigInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base_class import Base
from app.models._mixins import TimestampMixin


_SINGLETON_ID = 1


class LlmGlobalSetting(TimestampMixin, Base):
    __tablename__ = "llm_global_setting"

    SINGLETON_ID: ClassVar[int] = _SINGLETON_ID

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=False,
        default=lambda: _SINGLETON_ID,
    )
    default_chat_provider_id: Mapped[str] = mapped_column(String(64), nullable=False)
    default_embedding_provider_id: Mapped[str] = mapped_column(String(64), nullable=False)
