from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app.api.deps import get_rag_chat_session_service
from app.core.response import Result, success
from app.schemas.rag_chat import (
    CreateSessionRequest,
    SendMessageRequest,
    SessionDTO,
    SessionDetailDTO,
    SessionListItemDTO,
    UpdateKnowledgeBasesRequest,
    UpdateTitleRequest,
)
from app.services.rag_chat_session_service import RagChatSessionService


router = APIRouter(prefix="/rag-chat", tags=["rag-chat"])
RagChatSessionServiceDep = Annotated[RagChatSessionService, Depends(get_rag_chat_session_service)]


@router.post("/sessions")
def create_session(
    request: CreateSessionRequest,
    service: RagChatSessionServiceDep,
) -> Result[SessionDTO]:
    return success(service.create_session(request))


@router.get("/sessions")
def list_sessions(service: RagChatSessionServiceDep) -> Result[list[SessionListItemDTO]]:
    return success(service.list_sessions())


@router.get("/sessions/{session_id}")
def get_session_detail(
    session_id: int,
    service: RagChatSessionServiceDep,
) -> Result[SessionDetailDTO]:
    return success(service.get_session_detail(session_id))


@router.put("/sessions/{session_id}/title")
def update_session_title(
    session_id: int,
    request: UpdateTitleRequest,
    service: RagChatSessionServiceDep,
) -> Result[None]:
    service.update_session_title(session_id, request.title)
    return success()


@router.put("/sessions/{session_id}/pin")
def toggle_pin(
    session_id: int,
    service: RagChatSessionServiceDep,
) -> Result[None]:
    service.toggle_pin(session_id)
    return success()


@router.put("/sessions/{session_id}/knowledge-bases")
def update_session_knowledge_bases(
    session_id: int,
    request: UpdateKnowledgeBasesRequest,
    service: RagChatSessionServiceDep,
) -> Result[None]:
    service.update_session_knowledge_bases(session_id, request.knowledgeBaseIds)
    return success()


@router.delete("/sessions/{session_id}")
def delete_session(
    session_id: int,
    service: RagChatSessionServiceDep,
) -> Result[None]:
    service.delete_session(session_id)
    return success()


@router.post("/sessions/{session_id}/messages/stream")
def send_message_stream(
    session_id: int,
    request: SendMessageRequest,
    service: RagChatSessionServiceDep,
) -> StreamingResponse:
    """流式 SSE 响应。使用 event 模式，转义换行符。"""

    def event_stream():
        for chunk in service.send_message_stream(session_id, request.question):
            if chunk == "[DONE]":
                # 发送完成事件
                yield "event: end\ndata: [DONE]\n\n"
            else:
                # 转义换行符，避免破坏 SSE 格式
                escaped = chunk.replace("\n", "\\n").replace("\r", "\\r")
                yield f"data: {escaped}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream; charset=utf-8",
    )
