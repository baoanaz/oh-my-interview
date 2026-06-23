"""简历 API Schema"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ScoreDetailSchema(BaseModel):
    """评分明细"""

    contentScore: int = Field(description="内容完整性 (0-25)")
    structureScore: int = Field(description="结构清晰度 (0-20)")
    skillMatchScore: int = Field(description="技能匹配度 (0-25)")
    expressionScore: int = Field(description="表达专业性 (0-15)")
    projectScore: int = Field(description="项目经验 (0-15)")


class SuggestionSchema(BaseModel):
    """改进建议"""

    category: str = Field(description="建议类别")
    priority: str = Field(description="优先级")
    issue: str = Field(description="问题描述")
    recommendation: str = Field(description="具体建议")


class ResumeAnalysisResponseSchema(BaseModel):
    """简历分析响应"""

    overallScore: int = Field(description="总分 (0-100)")
    scoreDetail: ScoreDetailSchema = Field(description="评分明细")
    summary: str = Field(description="简历摘要")
    strengths: list[str] = Field(default_factory=list, description="优点列表")
    suggestions: list[SuggestionSchema] = Field(default_factory=list, description="改进建议")
    originalText: str = Field(default="", description="原始文本")


class StorageInfoSchema(BaseModel):
    """存储信息"""

    fileKey: str = Field(description="文件 Key")
    fileUrl: str = Field(description="文件 URL")
    resumeId: int | None = Field(default=None, description="简历 ID")


class ResumeInfoSchema(BaseModel):
    """简历基础信息"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    analyzeStatus: str


class UploadResponseSchema(BaseModel):
    """上传响应"""

    resume: ResumeInfoSchema | None = None
    storage: StorageInfoSchema
    duplicate: bool = False
    analysis: ResumeAnalysisResponseSchema | None = None
    message: str | None = None


class ResumeListItemSchema(BaseModel):
    """简历列表项"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    fileSize: int
    uploadedAt: datetime
    accessCount: int
    latestScore: int | None = None
    lastAnalyzedAt: datetime | None = None
    analyzeStatus: str
    analyzeError: str | None = None


class AnalysisHistorySchema(BaseModel):
    """分析历史项"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    overallScore: int | None = None
    contentScore: int | None = None
    structureScore: int | None = None
    skillMatchScore: int | None = None
    expressionScore: int | None = None
    projectScore: int | None = None
    summary: str | None = None
    analyzedAt: datetime
    strengths: list[str] = Field(default_factory=list)
    suggestions: list[dict] = Field(default_factory=list)


class ResumeDetailSchema(BaseModel):
    """简历详情"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    fileSize: int
    contentType: str
    storageUrl: str | None = None
    uploadedAt: datetime
    accessCount: int
    resumeText: str | None = None
    analyzeStatus: str
    analyzeError: str | None = None
    analyses: list[AnalysisHistorySchema] = Field(default_factory=list)
