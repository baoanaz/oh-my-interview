"""简历仓储"""

from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, joinedload

from app.models.resume import ResumeAnalysisEntity, ResumeEntity


class ResumeRepository:
    """简历仓储"""

    def __init__(self, session: Session) -> None:
        self.session = session

    def find_by_hash(self, file_hash: str) -> ResumeEntity | None:
        """按 SHA-256 哈希查找简历"""
        return self.session.scalar(
            select(ResumeEntity).where(ResumeEntity.file_hash == file_hash)
        )

    def find_by_id(self, resume_id: int) -> ResumeEntity | None:
        """按 ID 查找简历"""
        return self.session.get(ResumeEntity, resume_id)

    def find_by_id_with_analyses(self, resume_id: int) -> ResumeEntity | None:
        """按 ID 查找简历，包含分析历史"""
        return self.session.scalar(
            select(ResumeEntity)
            .options(joinedload(ResumeEntity.analyses))
            .where(ResumeEntity.id == resume_id)
        )

    def list_all(self) -> list[ResumeEntity]:
        """列出所有简历，按上传时间倒序"""
        return list(
            self.session.scalars(
                select(ResumeEntity).order_by(ResumeEntity.uploaded_at.desc())
            ).all()
        )

    def save(self, resume: ResumeEntity) -> ResumeEntity:
        """保存简历"""
        self.session.add(resume)
        self.session.flush()
        return resume

    def delete(self, resume_id: int) -> bool:
        """删除简历"""
        resume = self.find_by_id(resume_id)
        if resume is None:
            return False
        self.session.delete(resume)
        self.session.flush()
        return True

    def update(self, resume: ResumeEntity) -> ResumeEntity:
        """更新简历"""
        self.session.flush()
        return resume


class ResumeAnalysisRepository:
    """简历分析结果仓储"""

    def __init__(self, session: Session) -> None:
        self.session = session

    def save(self, analysis: ResumeAnalysisEntity) -> ResumeAnalysisEntity:
        """保存分析结果"""
        self.session.add(analysis)
        self.session.flush()
        return analysis

    def find_latest_by_resume_id(self, resume_id: int) -> ResumeAnalysisEntity | None:
        """查找简历的最新分析结果"""
        return self.session.scalar(
            select(ResumeAnalysisEntity)
            .where(ResumeAnalysisEntity.resume_id == resume_id)
            .order_by(ResumeAnalysisEntity.analyzed_at.desc())
            .limit(1)
        )

    def list_by_resume_id(self, resume_id: int) -> list[ResumeAnalysisEntity]:
        """列出简历的所有分析结果，按时间倒序"""
        return list(
            self.session.scalars(
                select(ResumeAnalysisEntity)
                .where(ResumeAnalysisEntity.resume_id == resume_id)
                .order_by(ResumeAnalysisEntity.analyzed_at.desc())
            ).all()
        )
