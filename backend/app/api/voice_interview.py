from typing import Annotated

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from app.api.deps import get_voice_interview_service
from app.core.errors import BusinessError
from app.core.response import Result, success
from app.schemas.voice_interview import (
    CreateVoiceSessionRequest,
    PauseSessionRequest,
    VoiceEvaluationStatusResponse,
    VoiceInterviewMessageDTO,
    VoiceSessionMeta,
    VoiceSessionResponse,
)
from app.services.voice_interview_service import VoiceInterviewService


router = APIRouter(prefix="/voice-interview", tags=["voice-interview"])
websocket_router = APIRouter(tags=["voice-interview-websocket"])
VoiceInterviewServiceDep = Annotated[
    VoiceInterviewService,
    Depends(get_voice_interview_service),
]


@router.post("/sessions")
def create_session(
    request: CreateVoiceSessionRequest,
    service: VoiceInterviewServiceDep,
) -> Result[VoiceSessionResponse]:
    return success(service.create_session(request))


@router.get("/sessions")
def list_sessions(
    service: VoiceInterviewServiceDep,
    userId: str | None = None,
    status: str | None = None,
) -> Result[list[VoiceSessionMeta]]:
    return success(service.get_all_sessions(user_id=userId, status=status))


@router.get("/sessions/{session_id}")
def get_session(
    session_id: int,
    service: VoiceInterviewServiceDep,
) -> Result[VoiceSessionResponse]:
    return success(service.get_session(session_id))


@router.post("/sessions/{session_id}/end")
def end_session(
    session_id: int,
    service: VoiceInterviewServiceDep,
) -> Result[None]:
    service.end_session(session_id)
    return success()


@router.put("/sessions/{session_id}/pause")
def pause_session(
    session_id: int,
    request: PauseSessionRequest,
    service: VoiceInterviewServiceDep,
) -> Result[None]:
    service.pause_session(session_id, request.reason)
    return success()


@router.put("/sessions/{session_id}/resume")
def resume_session(
    session_id: int,
    service: VoiceInterviewServiceDep,
) -> Result[VoiceSessionResponse]:
    return success(service.resume_session(session_id))


@router.delete("/sessions/{session_id}")
def delete_session(
    session_id: int,
    service: VoiceInterviewServiceDep,
) -> Result[None]:
    service.delete_session(session_id)
    return success()


@router.get("/sessions/{session_id}/messages")
def get_messages(
    session_id: int,
    service: VoiceInterviewServiceDep,
) -> Result[list[VoiceInterviewMessageDTO]]:
    return success(service.get_messages(session_id))


@router.get("/sessions/{session_id}/evaluation")
def get_evaluation(
    session_id: int,
    service: VoiceInterviewServiceDep,
) -> Result[VoiceEvaluationStatusResponse]:
    return success(service.get_evaluation_status(session_id))


@router.post("/sessions/{session_id}/evaluation")
def generate_evaluation(
    session_id: int,
    service: VoiceInterviewServiceDep,
) -> Result[VoiceEvaluationStatusResponse]:
    return success(service.generate_evaluation(session_id))


@websocket_router.websocket("/ws/voice-interview/{session_id}")
async def voice_interview_websocket(
    websocket: WebSocket,
    session_id: int,
    service: VoiceInterviewServiceDep,
) -> None:
    await websocket.accept()
    try:
        service.get_session(session_id)
    except BusinessError as exc:
        await websocket.send_json({"type": "error", "message": exc.message})
        await websocket.close(code=1008)
        return

    await websocket.send_json(
        {
            "type": "control",
            "action": "welcome",
            "message": "连接成功，准备开始语音面试",
        }
    )
    await websocket.send_json(
        {
            "type": "control",
            "action": "asr_ready",
            "message": "Python 基础切片已连接，真实 ASR/TTS 后置",
        }
    )

    if not service.get_messages(session_id):
        opening = _opening_question(service.get_session(session_id).currentPhase)
        service.save_message(session_id, user_text=None, ai_text=opening)
        await websocket.send_json({"type": "text", "content": opening, "final": True})

    try:
        while True:
            message = await websocket.receive_json()
            msg_type = message.get("type")
            if msg_type == "audio":
                await websocket.send_json(
                    {
                        "type": "error",
                        "message": "当前 Python 基础切片尚未接入实时语音识别，请使用文本提交。",
                    }
                )
                continue

            if msg_type != "control":
                await websocket.send_json({"type": "error", "message": "不支持的消息类型"})
                continue

            action = message.get("action")
            data = message.get("data")
            if action == "submit":
                text = _extract_submit_text(message, data)
                if not text:
                    await websocket.send_json({"type": "error", "message": "回答内容为空"})
                    continue
                response = _next_placeholder_question(text)
                service.save_message(session_id, user_text=text, ai_text=response)
                await websocket.send_json(
                    {"type": "subtitle", "text": text, "isFinal": True}
                )
                await websocket.send_json(
                    {"type": "text", "content": response, "final": True}
                )
                continue

            if action == "start_phase":
                phase = str(message.get("phase") or (data or {}).get("phase") or "")
                session = service.start_phase(session_id, phase)
                await websocket.send_json(
                    {
                        "type": "control",
                        "action": "phase_started",
                        "message": session.currentPhase,
                    }
                )
                continue

            if action == "end_interview":
                service.end_session(session_id)
                await websocket.send_json(
                    {
                        "type": "control",
                        "action": "ended",
                        "message": "语音面试已结束",
                    }
                )
                await websocket.close(code=1000)
                return

            await websocket.send_json({"type": "control", "action": action or "noop"})
    except WebSocketDisconnect:
        return


def _extract_submit_text(message: dict, data: object) -> str:
    if isinstance(data, dict):
        value = data.get("text") or data.get("content") or data.get("answer")
        if value is not None:
            return str(value).strip()
    return str(message.get("text") or message.get("content") or "").strip()


def _opening_question(phase: str) -> str:
    if phase == "PROJECT":
        return "你好，我是本场面试官。请先介绍一个你深度参与的项目，说明业务目标、你的职责和核心技术栈。"
    if phase == "HR":
        return "你好，我是本场面试官。请先做一个简短自我介绍，并说明你为什么关注这个岗位。"
    return "你好，我是本场面试官。请先介绍一个你负责的后端项目，说明业务目标、核心模块和关键技术取舍。"


def _next_placeholder_question(user_text: str) -> str:
    if "项目" in user_text or "系统" in user_text:
        return "你提到了项目经验，请继续说明其中一个关键技术决策，以及为什么没有选择其他方案。"
    if "数据库" in user_text or "SQL" in user_text:
        return "请进一步说明这个数据库设计里最重要的一张表，以及索引和事务边界如何处理。"
    return "请结合一个具体经历继续展开：当时的背景是什么，你采取了哪些动作，最后结果如何？"
