"""简历服务"""

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from pydantic import BaseModel, Field

from app.ai.openai_compatible import OpenAICompatibleChatClient
from app.ai.structured_output import StructuredOutputInvoker
from app.core.config import Settings, get_settings
from app.core.errors import BusinessError, ErrorCode
from app.core.prompt_security import PromptSanitizer
from app.infrastructure.file_services import (
    ContentTypeDetectionService,
    DocumentParseService,
    FileHashService,
    FileValidationService,
    LocalFileStorageService,
    StoredFile,
)
from app.models.resume import ResumeAnalysisEntity, ResumeEntity
from app.repositories.resume_repository import ResumeAnalysisRepository, ResumeRepository
from app.services.llm_provider_service import ProviderRuntimeConfig
from app.services.prompt_template_service import PromptTemplateService

logger = logging.getLogger(__name__)


# ========== Analysis Response Schema ==========


class ScoreDetail(BaseModel):
    """评分明细"""

    contentScore: int = Field(ge=0, le=25, description="内容完整性 (0-25)")
    structureScore: int = Field(ge=0, le=20, description="结构清晰度 (0-20)")
    skillMatchScore: int = Field(ge=0, le=25, description="技能匹配度 (0-25)")
    expressionScore: int = Field(ge=0, le=15, description="表达专业性 (0-15)")
    projectScore: int = Field(ge=0, le=15, description="项目经验 (0-15)")


class Suggestion(BaseModel):
    """改进建议"""

    category: str = Field(description="建议类别")
    priority: str = Field(description="优先级")
    issue: str = Field(description="问题描述")
    recommendation: str = Field(description="具体建议")


class ResumeAnalysisResponse(BaseModel):
    """简历分析响应"""

    overallScore: int = Field(ge=0, le=100, description="总分 (0-100)")
    scoreDetail: ScoreDetail = Field(description="评分明细")
    summary: str = Field(description="简历摘要")
    strengths: list[str] = Field(default_factory=list, description="优点列表")
    suggestions: list[Suggestion] = Field(default_factory=list, description="改进建议")
    originalText: str = Field(default="", description="原始文本")


# ========== Service DTOs ==========


@dataclass(frozen=True)
class UploadResult:
    """上传结果"""

    resume: dict
    storage: dict
    duplicate: bool
    analysis: ResumeAnalysisResponse | None = None
    message: str | None = None


@dataclass(frozen=True)
class ResumeListItem:
    """简历列表项"""

    id: int
    filename: str
    fileSize: int
    uploadedAt: datetime
    accessCount: int
    latestScore: int | None
    lastAnalyzedAt: datetime | None
    analyzeStatus: str
    analyzeError: str | None


@dataclass(frozen=True)
class AnalysisHistoryItem:
    """分析历史项"""

    id: int
    overallScore: int | None
    contentScore: int | None
    structureScore: int | None
    skillMatchScore: int | None
    expressionScore: int | None
    projectScore: int | None
    summary: str | None
    analyzedAt: datetime
    strengths: list[str]
    suggestions: list[dict]


@dataclass(frozen=True)
class ResumeDetail:
    """简历详情"""

    id: int
    filename: str
    fileSize: int
    contentType: str
    storageUrl: str | None
    uploadedAt: datetime
    accessCount: int
    resumeText: str | None
    analyzeStatus: str
    analyzeError: str | None
    analyses: list[AnalysisHistoryItem]


# ========== Resume Service ==========


class ResumeService:
    """简历服务"""

    def __init__(
        self,
        resume_repository: ResumeRepository,
        analysis_repository: ResumeAnalysisRepository,
        *,
        storage_service: LocalFileStorageService,
        chat_client: OpenAICompatibleChatClient | None = None,
        runtime_config_provider: Callable[[], ProviderRuntimeConfig] | None = None,
        prompt_template_service: PromptTemplateService | None = None,
        prompt_sanitizer: PromptSanitizer | None = None,
        structured_output_invoker: StructuredOutputInvoker | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.resume_repository = resume_repository
        self.analysis_repository = analysis_repository
        self.storage_service = storage_service
        self.chat_client = chat_client or OpenAICompatibleChatClient()
        self.runtime_config_provider = runtime_config_provider
        self.prompt_template_service = prompt_template_service or PromptTemplateService()
        self.prompt_sanitizer = prompt_sanitizer or PromptSanitizer()
        self.structured_output_invoker = structured_output_invoker or StructuredOutputInvoker()
        self.settings = settings or get_settings()

        self.file_validation_service = FileValidationService()
        self.content_type_service = ContentTypeDetectionService()
        self.document_parse_service = DocumentParseService()
        self.file_hash_service = FileHashService()

    def upload_and_analyze(
        self,
        *,
        filename: str,
        content_type: str | None,
        content: bytes,
    ) -> UploadResult:
        """上传简历并分析"""
        logger.info("收到简历上传: %s, 大小: %d bytes", filename, len(content))

        # 1. 验证文件
        self.file_validation_service.validate_resume_file(
            filename=filename, content_type=content_type, content=content
        )

        # 2. 检测内容类型
        detected_type = self.content_type_service.detect_content_type(
            filename=filename, content_type=content_type, content=content
        )

        # 3. 计算哈希并检查去重
        file_hash = self.file_hash_service.calculate_hash(content)
        existing = self.resume_repository.find_by_hash(file_hash)
        if existing is not None:
            logger.info("检测到重复简历: resumeId=%d", existing.id)
            return self._handle_duplicate(existing)

        # 4. 解析简历文本
        resume_text = self.document_parse_service.parse_content(
            content=content, filename=filename, content_type=detected_type
        )
        if not resume_text.strip():
            raise BusinessError(
                ErrorCode.RESUME_PARSE_FAILED,
                "无法从文件中提取文本内容，请确保文件不是扫描版 PDF",
            )

        # 5. 存储文件
        stored = self.storage_service.upload_resume(filename=filename, content=content)

        # 6. 保存简历到数据库
        resume = ResumeEntity(
            file_hash=file_hash,
            original_filename=filename,
            file_size=len(content),
            content_type=detected_type,
            storage_key=stored.key,
            storage_url=stored.url,
            resume_text=resume_text,
            uploaded_at=datetime.now(UTC),
            last_accessed_at=datetime.now(UTC),
            access_count=1,
            analyze_status="PENDING",
            analyze_error=None,
        )
        self.resume_repository.save(resume)
        logger.info("简历已保存: resumeId=%d", resume.id)

        # 7. 同步分析
        analysis = self._analyze_resume(resume)

        return UploadResult(
            resume={
                "id": resume.id,
                "filename": resume.original_filename,
                "analyzeStatus": resume.analyze_status,
            },
            storage={
                "fileKey": stored.key,
                "fileUrl": stored.url,
                "resumeId": resume.id,
            },
            duplicate=False,
            analysis=analysis,
        )

    def list_resumes(self) -> list[ResumeListItem]:
        """列出所有简历"""
        resumes = self.resume_repository.list_all()
        items = []
        for resume in resumes:
            latest = self.analysis_repository.find_latest_by_resume_id(resume.id)
            items.append(
                ResumeListItem(
                    id=resume.id,
                    filename=resume.original_filename,
                    fileSize=resume.file_size,
                    uploadedAt=resume.uploaded_at,
                    accessCount=resume.access_count,
                    latestScore=latest.overall_score if latest else None,
                    lastAnalyzedAt=latest.analyzed_at if latest else None,
                    analyzeStatus=resume.analyze_status,
                    analyzeError=resume.analyze_error,
                )
            )
        return items

    def get_resume_detail(self, resume_id: int) -> ResumeDetail:
        """获取简历详情"""
        resume = self.resume_repository.find_by_id_with_analyses(resume_id)
        if resume is None:
            raise BusinessError(ErrorCode.RESUME_NOT_FOUND, "简历不存在")

        resume.increment_access_count()
        self.resume_repository.update(resume)

        analyses = self.analysis_repository.list_by_resume_id(resume_id)
        analysis_items = [self._to_analysis_history_item(a) for a in analyses]

        return ResumeDetail(
            id=resume.id,
            filename=resume.original_filename,
            fileSize=resume.file_size,
            contentType=resume.content_type,
            storageUrl=resume.storage_url,
            uploadedAt=resume.uploaded_at,
            accessCount=resume.access_count,
            resumeText=resume.resume_text,
            analyzeStatus=resume.analyze_status,
            analyzeError=resume.analyze_error,
            analyses=analysis_items,
        )

    def delete_resume(self, resume_id: int) -> None:
        """删除简历"""
        resume = self.resume_repository.find_by_id(resume_id)
        if resume is None:
            raise BusinessError(ErrorCode.RESUME_NOT_FOUND, "简历不存在")

        # 删除存储文件
        self.storage_service.delete_knowledge_base(resume.storage_key)

        # 删除数据库记录
        self.resume_repository.delete(resume_id)
        logger.info("简历已删除: resumeId=%d", resume_id)

    def reanalyze(self, resume_id: int) -> None:
        """重新分析简历"""
        resume = self.resume_repository.find_by_id(resume_id)
        if resume is None:
            raise BusinessError(ErrorCode.RESUME_NOT_FOUND, "简历不存在")

        if not resume.resume_text or not resume.resume_text.strip():
            raise BusinessError(
                ErrorCode.RESUME_PARSE_FAILED,
                "简历文本为空，无法重新分析",
            )

        resume.analyze_status = "PENDING"
        resume.analyze_error = None
        self.resume_repository.update(resume)

        self._analyze_resume(resume)
        logger.info("简历重新分析完成: resumeId=%d", resume_id)

    def _handle_duplicate(self, resume: ResumeEntity) -> UploadResult:
        """处理重复简历"""
        resume.increment_access_count()
        self.resume_repository.update(resume)

        latest = self.analysis_repository.find_latest_by_resume_id(resume.id)
        analysis = None
        if latest:
            analysis = self._to_analysis_response(latest, resume.resume_text or "")

        return UploadResult(
            resume={
                "id": resume.id,
                "filename": resume.original_filename,
                "analyzeStatus": resume.analyze_status,
            },
            storage={
                "fileKey": resume.storage_key or "",
                "fileUrl": resume.storage_url or "",
                "resumeId": resume.id,
            },
            duplicate=True,
            analysis=analysis,
            message="检测到相同简历，已返回历史分析结果" if analysis else None,
        )

    def _analyze_resume(self, resume: ResumeEntity) -> ResumeAnalysisResponse | None:
        """分析简历"""
        if self.runtime_config_provider is None:
            logger.warning("未配置 runtime_config_provider，跳过分析")
            resume.analyze_status = "FAILED"
            resume.analyze_error = "AI 服务未配置"
            self.resume_repository.update(resume)
            return None

        resume.analyze_status = "PROCESSING"
        self.resume_repository.update(resume)

        try:
            # 渲染 prompt
            system_prompt = self.prompt_template_service.render(
                self.settings.resume_analysis_system_prompt_template, {}
            )
            user_prompt = self.prompt_template_service.render(
                self.settings.resume_analysis_user_prompt_template,
                {"resumeText": resume.resume_text or ""},
            )

            # 调用 LLM
            runtime_config = self.runtime_config_provider()

            def call_model(sys_prompt: str, usr_prompt: str) -> str:
                return self.chat_client.chat(runtime_config, sys_prompt, usr_prompt)

            response = self.structured_output_invoker.invoke(
                call_model,
                system_prompt,
                user_prompt,
                ResumeAnalysisResponse,
                "简历分析失败：",
                "简历分析",
                ErrorCode.RESUME_ANALYSIS_FAILED,
            )

            # 保存分析结果
            analysis = ResumeAnalysisEntity(
                resume_id=resume.id,
                overall_score=response.overallScore,
                content_score=response.scoreDetail.contentScore,
                structure_score=response.scoreDetail.structureScore,
                skill_match_score=response.scoreDetail.skillMatchScore,
                expression_score=response.scoreDetail.expressionScore,
                project_score=response.scoreDetail.projectScore,
                summary=response.summary,
                strengths_json=json.dumps(response.strengths, ensure_ascii=False),
                suggestions_json=json.dumps(
                    [s.model_dump() for s in response.suggestions], ensure_ascii=False
                ),
                analyzed_at=datetime.now(UTC),
            )
            self.analysis_repository.save(analysis)

            resume.analyze_status = "COMPLETED"
            resume.analyze_error = None
            self.resume_repository.update(resume)

            # 附加原始文本
            return ResumeAnalysisResponse(
                overallScore=response.overallScore,
                scoreDetail=response.scoreDetail,
                summary=response.summary,
                strengths=response.strengths,
                suggestions=response.suggestions,
                originalText=resume.resume_text or "",
            )

        except Exception as exc:
            logger.error("简历分析失败: resumeId=%d, error=%s", resume.id, exc, exc_info=True)
            resume.analyze_status = "FAILED"
            resume.analyze_error = str(exc)[:500]
            self.resume_repository.update(resume)
            return None

    def _to_analysis_response(
        self, analysis: ResumeAnalysisEntity, original_text: str
    ) -> ResumeAnalysisResponse:
        """转换分析实体为响应"""
        strengths = []
        if analysis.strengths_json:
            try:
                strengths = json.loads(analysis.strengths_json)
            except json.JSONDecodeError:
                pass

        suggestions = []
        if analysis.suggestions_json:
            try:
                raw = json.loads(analysis.suggestions_json)
                suggestions = [Suggestion(**s) for s in raw]
            except (json.JSONDecodeError, Exception):
                pass

        return ResumeAnalysisResponse(
            overallScore=analysis.overall_score or 0,
            scoreDetail=ScoreDetail(
                contentScore=analysis.content_score or 0,
                structureScore=analysis.structure_score or 0,
                skillMatchScore=analysis.skill_match_score or 0,
                expressionScore=analysis.expression_score or 0,
                projectScore=analysis.project_score or 0,
            ),
            summary=analysis.summary or "",
            strengths=strengths,
            suggestions=suggestions,
            originalText=original_text,
        )

    def _to_analysis_history_item(self, analysis: ResumeAnalysisEntity) -> AnalysisHistoryItem:
        """转换分析实体为历史项"""
        strengths = []
        if analysis.strengths_json:
            try:
                strengths = json.loads(analysis.strengths_json)
            except json.JSONDecodeError:
                pass

        suggestions = []
        if analysis.suggestions_json:
            try:
                suggestions = json.loads(analysis.suggestions_json)
            except json.JSONDecodeError:
                pass

        return AnalysisHistoryItem(
            id=analysis.id,
            overallScore=analysis.overall_score,
            contentScore=analysis.content_score,
            structureScore=analysis.structure_score,
            skillMatchScore=analysis.skill_match_score,
            expressionScore=analysis.expression_score,
            projectScore=analysis.project_score,
            summary=analysis.summary,
            analyzedAt=analysis.analyzed_at,
            strengths=strengths,
            suggestions=suggestions,
        )
