from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import Response, StreamingResponse

from app.api.deps import get_knowledge_base_service
from app.core.response import Result, success
from app.schemas.knowledge_base import (
    KnowledgeBaseItem,
    KnowledgeBaseStats,
    QueryRequest,
    QueryResponse,
    UpdateCategoryRequest,
    UploadKnowledgeBaseResponse,
)
from app.services.knowledge_base_service import KnowledgeBaseService


router = APIRouter(prefix="/knowledgebase", tags=["knowledgebase"])
KnowledgeBaseServiceDep = Annotated[KnowledgeBaseService, Depends(get_knowledge_base_service)]


@router.get("/list")
def list_knowledge_bases(
    service: KnowledgeBaseServiceDep,
    sortBy: str | None = None,
    vectorStatus: str | None = None,
) -> Result[list[KnowledgeBaseItem]]:
    return success(
        service.list_knowledge_bases(
            sort_by=sortBy,
            vector_status=vectorStatus,
        )
    )


@router.post("/query")
def query_knowledge_base(
    request: QueryRequest,
    service: KnowledgeBaseServiceDep,
) -> Result[QueryResponse]:
    return success(service.query_knowledge_base(request))


@router.post("/query/stream")
def query_knowledge_base_stream(
    request: QueryRequest,
    service: KnowledgeBaseServiceDep,
) -> StreamingResponse:
    stream = service.query_knowledge_base_stream(request)
    return StreamingResponse(
        (f"data: {chunk}\n\n" for chunk in stream),
        media_type="text/event-stream; charset=utf-8",
    )


@router.get("/categories")
def get_all_categories(service: KnowledgeBaseServiceDep) -> Result[list[str]]:
    return success(service.get_all_categories())


@router.get("/category/{category}")
def get_by_category(
    category: str,
    service: KnowledgeBaseServiceDep,
) -> Result[list[KnowledgeBaseItem]]:
    return success(service.list_by_category(category))


@router.get("/uncategorized")
def get_uncategorized(service: KnowledgeBaseServiceDep) -> Result[list[KnowledgeBaseItem]]:
    return success(service.list_by_category(None))


@router.get("/search")
def search(
    service: KnowledgeBaseServiceDep,
    keyword: str | None = None,
) -> Result[list[KnowledgeBaseItem]]:
    return success(service.search(keyword))


@router.get("/stats")
def get_statistics(service: KnowledgeBaseServiceDep) -> Result[KnowledgeBaseStats]:
    return success(service.get_statistics())


@router.post("/upload")
async def upload_knowledge_base(
    service: KnowledgeBaseServiceDep,
    file: UploadFile = File(...),
    name: str | None = Form(default=None),
    category: str | None = Form(default=None),
) -> Result[UploadKnowledgeBaseResponse]:
    content = await file.read()
    return success(
        service.upload_knowledge_base(
            filename=file.filename or "upload",
            content_type=file.content_type,
            content=content,
            name=name,
            category=category,
        )
    )


@router.get("/{knowledge_base_id}/download")
def download_knowledge_base(
    knowledge_base_id: int,
    service: KnowledgeBaseServiceDep,
) -> Response:
    downloaded = service.download_knowledge_base(knowledge_base_id)
    encoded_filename = quote(downloaded.filename)
    return Response(
        content=downloaded.content,
        media_type=downloaded.content_type,
        headers={
            "Content-Disposition": (
                f'attachment; filename="{encoded_filename}"; '
                f"filename*=UTF-8''{encoded_filename}"
            )
        },
    )


@router.put("/{knowledge_base_id}/category")
def update_category(
    knowledge_base_id: int,
    request: UpdateCategoryRequest,
    service: KnowledgeBaseServiceDep,
) -> Result[None]:
    service.update_category(knowledge_base_id, request)
    return success()


@router.post("/{knowledge_base_id}/revectorize")
def revectorize(
    knowledge_base_id: int,
    service: KnowledgeBaseServiceDep,
) -> Result[None]:
    service.revectorize(knowledge_base_id)
    return success()


@router.get("/{knowledge_base_id}")
def get_knowledge_base(
    knowledge_base_id: int,
    service: KnowledgeBaseServiceDep,
) -> Result[KnowledgeBaseItem]:
    return success(service.get_knowledge_base(knowledge_base_id))


@router.delete("/{knowledge_base_id}")
def delete_knowledge_base(
    knowledge_base_id: int,
    service: KnowledgeBaseServiceDep,
) -> Result[None]:
    service.delete_knowledge_base(knowledge_base_id)
    return success()
