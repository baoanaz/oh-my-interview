from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Response

from app.api.deps import get_interview_session_service
from app.core.response import Result, success
from app.schemas.interview import (
    CreateInterviewRequest,
    CurrentQuestionResponse,
    InterviewDetailDTO,
    InterviewReportDTO,
    InterviewSessionDTO,
    SessionListItemDTO,
    SubmitAnswerBody,
    SubmitAnswerRequest,
    SubmitAnswerResponse,
)
from app.services.interview_session_service import InterviewSessionService


router = APIRouter(prefix="/interview", tags=["interview"])
InterviewSessionServiceDep = Annotated[
    InterviewSessionService,
    Depends(get_interview_session_service),
]


@router.get("/sessions")
def list_sessions(
    service: InterviewSessionServiceDep,
) -> Result[list[SessionListItemDTO]]:
    return success(service.list_sessions())


@router.post("/sessions")
def create_session(
    request: CreateInterviewRequest,
    service: InterviewSessionServiceDep,
) -> Result[InterviewSessionDTO]:
    return success(service.create_session(request))


@router.get("/sessions/unfinished/{resume_id}")
def find_unfinished_session(
    resume_id: int,
    service: InterviewSessionServiceDep,
) -> Result[InterviewSessionDTO]:
    return success(service.find_unfinished_session_or_throw(resume_id))


@router.get("/sessions/{session_id}")
def get_session(
    session_id: str,
    service: InterviewSessionServiceDep,
) -> Result[InterviewSessionDTO]:
    return success(service.get_session(session_id))


@router.get("/sessions/{session_id}/question")
def get_current_question(
    session_id: str,
    service: InterviewSessionServiceDep,
) -> Result[CurrentQuestionResponse]:
    return success(service.get_current_question(session_id))


@router.post("/sessions/{session_id}/answers")
def submit_answer(
    session_id: str,
    request: SubmitAnswerBody,
    service: InterviewSessionServiceDep,
) -> Result[SubmitAnswerResponse]:
    return success(
        service.submit_answer(
            SubmitAnswerRequest(
                sessionId=session_id,
                questionIndex=request.questionIndex,
                answer=request.answer,
            )
        )
    )


@router.put("/sessions/{session_id}/answers")
def save_answer(
    session_id: str,
    request: SubmitAnswerBody,
    service: InterviewSessionServiceDep,
) -> Result[None]:
    service.save_answer(
        SubmitAnswerRequest(
            sessionId=session_id,
            questionIndex=request.questionIndex,
            answer=request.answer,
        )
    )
    return success()


@router.post("/sessions/{session_id}/complete")
def complete_interview(
    session_id: str,
    service: InterviewSessionServiceDep,
) -> Result[None]:
    service.complete_interview(session_id)
    return success()


@router.get("/sessions/{session_id}/report")
def get_report(
    session_id: str,
    service: InterviewSessionServiceDep,
) -> Result[InterviewReportDTO]:
    return success(service.generate_report(session_id))


@router.get("/sessions/{session_id}/details")
def get_interview_detail(
    session_id: str,
    service: InterviewSessionServiceDep,
) -> Result[InterviewDetailDTO]:
    return success(service.get_interview_detail(session_id))


@router.get("/sessions/{session_id}/export")
def export_interview_pdf(
    session_id: str,
    service: InterviewSessionServiceDep,
) -> Response:
    filename = quote(f"模拟面试报告_{session_id}.pdf")
    return Response(
        content=service.export_interview_pdf(session_id),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
        },
    )


@router.delete("/sessions/{session_id}")
def delete_interview(
    session_id: str,
    service: InterviewSessionServiceDep,
) -> Result[None]:
    service.delete_interview(session_id)
    return success()
