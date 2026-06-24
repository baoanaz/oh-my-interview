from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import get_interview_schedule_service
from app.core.response import Result, success
from app.schemas.interview_schedule import (
    CreateInterviewScheduleRequest,
    InterviewScheduleDTO,
    InterviewStatus,
    ParseInterviewScheduleRequest,
    ParseInterviewScheduleResponse,
)
from app.services.interview_schedule_service import InterviewScheduleService


router = APIRouter(prefix="/interview-schedule", tags=["interview-schedule"])
InterviewScheduleServiceDep = Annotated[
    InterviewScheduleService,
    Depends(get_interview_schedule_service),
]


@router.post("/parse")
def parse_interview_schedule(
    request: ParseInterviewScheduleRequest,
    service: InterviewScheduleServiceDep,
) -> Result[ParseInterviewScheduleResponse]:
    return success(service.parse(request))


@router.post("")
def create_interview_schedule(
    request: CreateInterviewScheduleRequest,
    service: InterviewScheduleServiceDep,
) -> Result[InterviewScheduleDTO]:
    return success(service.create(request))


@router.get("")
def list_interview_schedules(
    service: InterviewScheduleServiceDep,
    status: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> Result[list[InterviewScheduleDTO]]:
    return success(service.get_all(status, start, end))


@router.get("/{schedule_id}")
def get_interview_schedule(
    schedule_id: int,
    service: InterviewScheduleServiceDep,
) -> Result[InterviewScheduleDTO]:
    return success(service.get_by_id(schedule_id))


@router.put("/{schedule_id}")
def update_interview_schedule(
    schedule_id: int,
    request: CreateInterviewScheduleRequest,
    service: InterviewScheduleServiceDep,
) -> Result[InterviewScheduleDTO]:
    return success(service.update(schedule_id, request))


@router.delete("/{schedule_id}")
def delete_interview_schedule(
    schedule_id: int,
    service: InterviewScheduleServiceDep,
) -> Result[None]:
    service.delete(schedule_id)
    return success()


@router.patch("/{schedule_id}/status")
@router.put("/{schedule_id}/status")
def update_interview_schedule_status(
    schedule_id: int,
    status: InterviewStatus,
    service: InterviewScheduleServiceDep,
) -> Result[InterviewScheduleDTO]:
    return success(service.update_status(schedule_id, status))
