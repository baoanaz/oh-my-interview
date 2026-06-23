"""简历实体和分析结果实体"""

from datetime import UTC, datetime

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base_class import Base


class ResumeEntity(Base):
    """简历实体，用于去重和持久化"""

    __tablename__ = "resumes"
    __table_args__ = (
        Index("idx_resume_hash", "file_hash", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # 文件内容的 SHA-256 哈希值，用于去重
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)

    # 原始文件名
    original_filename: Mapped[str] = mapped_column(String(500), nullable=False)

    # 文件大小（字节）
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)

    # 文件类型
    content_type: Mapped[str] = mapped_column(String(200), nullable=False)

    # 存储 Key
    storage_key: Mapped[str] = mapped_column(String(500), nullable=True)

    # 存储 URL
    storage_url: Mapped[str] = mapped_column(String(1000), nullable=True)

    # 解析后的简历文本
    resume_text: Mapped[str] = mapped_column(Text, nullable=True)

    # 上传时间
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=lambda: datetime.now(UTC))

    # 最后访问时间
    last_accessed_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)

    # 访问次数
    access_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    # 分析状态（PENDING / PROCESSING / COMPLETED / FAILED）
    analyze_status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")

    # 分析错误信息（失败时记录）
    analyze_error: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # 关联的分析结果
    analyses = relationship(
        "ResumeAnalysisEntity",
        back_populates="resume",
        cascade="all, delete-orphan",
        order_by="ResumeAnalysisEntity.analyzed_at.desc()",
        lazy="select",
    )

    def increment_access_count(self) -> None:
        self.access_count += 1
        self.last_accessed_at = datetime.now(UTC)


class ResumeAnalysisEntity(Base):
    """简历评测结果实体"""

    __tablename__ = "resume_analyses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # 关联的简历
    resume_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("resumes.id", ondelete="CASCADE"), nullable=False
    )

    # 总分 (0-100)
    overall_score: Mapped[int] = mapped_column(Integer, nullable=True)

    # 各维度评分
    content_score: Mapped[int] = mapped_column(Integer, nullable=True)  # 内容完整性 (0-25)
    structure_score: Mapped[int] = mapped_column(Integer, nullable=True)  # 结构清晰度 (0-20)
    skill_match_score: Mapped[int] = mapped_column(Integer, nullable=True)  # 技能匹配度 (0-25)
    expression_score: Mapped[int] = mapped_column(Integer, nullable=True)  # 表达专业性 (0-15)
    project_score: Mapped[int] = mapped_column(Integer, nullable=True)  # 项目经验 (0-15)

    # 简历摘要
    summary: Mapped[str] = mapped_column(Text, nullable=True)

    # 优点列表 (JSON 格式)
    strengths_json: Mapped[str] = mapped_column(Text, nullable=True)

    # 改进建议列表 (JSON 格式)
    suggestions_json: Mapped[str] = mapped_column(Text, nullable=True)

    # 评测时间
    analyzed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=lambda: datetime.now(UTC))

    resume = relationship("ResumeEntity", back_populates="analyses")
