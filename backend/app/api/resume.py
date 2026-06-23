"""简历 API Router"""

from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile

from app.api.deps import get_resume_service
from app.core.response import Result, success
from app.schemas.resume import (
    ResumeDetailSchema,
    ResumeListItemSchema,
    UploadResponseSchema,
)
from app.services.resume_service import ResumeService


router = APIRouter(prefix="/resumes", tags=["resumes"])
ResumeServiceDep = Annotated[ResumeService, Depends(get_resume_service)]


@router.post("/upload")
async def upload_and_analyze(
    service: ResumeServiceDep,
    file: UploadFile = File(...),
) -> Result[UploadResponseSchema]:
    """上传简历并分析"""
    content = await file.read()
    result = service.upload_and_analyze(
        filename=file.filename or "resume",
        content_type=file.content_type,
        content=content,
    )

    response = UploadResponseSchema(
        resume=result.resume if result.resume else None,
        storage=result.storage,
        duplicate=result.duplicate,
        analysis=result.analysis,
        message=result.message,
    )

    if result.duplicate and result.analysis:
        return success(response, message=result.message)
    return success(response)


@router.get("")
def list_resumes(service: ResumeServiceDep) -> Result[list[ResumeListItemSchema]]:
    """列出所有简历"""
    items = service.list_resumes()
    return success([ResumeListItemSchema.model_validate(item, from_attributes=True) for item in items])


@router.get("/health")
def health_check() -> Result[dict]:
    """健康检查"""
    return success({"status": "UP", "service": "AI Interview Platform - Resume Service"})


@router.get("/{resume_id}/detail")
def get_resume_detail(
    resume_id: int,
    service: ResumeServiceDep,
) -> Result[ResumeDetailSchema]:
    """获取简历详情"""
    detail = service.get_resume_detail(resume_id)
    return success(ResumeDetailSchema.model_validate(detail, from_attributes=True))


@router.delete("/{resume_id}")
def delete_resume(
    resume_id: int,
    service: ResumeServiceDep,
) -> Result[None]:
    """删除简历"""
    service.delete_resume(resume_id)
    return success()


@router.post("/{resume_id}/reanalyze")
def reanalyze(
    resume_id: int,
    service: ResumeServiceDep,
) -> Result[None]:
    """重新分析简历"""
    service.reanalyze(resume_id)
    return success()
