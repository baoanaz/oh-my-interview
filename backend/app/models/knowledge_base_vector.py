from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base_class import Base


class VectorStoreEntry(Base):
    __tablename__ = "vector_store"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    document_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSON,
        nullable=False,
        default=dict,
    )
    embedding: Mapped[list[float]] = mapped_column(
        Vector(1024).with_variant(JSON, "sqlite"),
        nullable=False,
    )
