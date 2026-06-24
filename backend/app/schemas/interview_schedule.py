"""面试日程 API DTO"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


InterviewStatus = Literal["PENDING", "COMPLETED", "CANCELLED", "RESCHEDULED"]
InterviewType = Literal["ONSITE", "VIDEO", "PHONE"]
ParseSource = Literal["feishu", "tencent", "zoom", "other"]
ParseMethod = Literal["rule", "ai", "none"]


class CreateInterviewScheduleRequest(BaseModel):
    companyName: str = Field(min_length=1)
    position: str = Field(min_length=1)
    interviewTime: datetime
    interviewType: InterviewType | None = "VIDEO"
    meetingLink: str | None = None
    roundNumber: int | None = Field(default=1, ge=1, le=10)
    interviewer: str | None = None
    notes: str | None = None

    @field_validator("companyName", "position")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("字段不能为空")
        return stripped


class InterviewScheduleDTO(BaseModel):
    id: int
    companyName: str
    position: str
    interviewTime: datetime
    interviewType: str | None = None
    meetingLink: str | None = None
    roundNumber: int | None = None
    interviewer: str | None = None
    notes: str | None = None
    status: InterviewStatus
    createdAt: datetime
    updatedAt: datetime


class ParseInterviewScheduleRequest(BaseModel):
    rawText: str
    source: ParseSource | None = None


class ParseInterviewScheduleResponse(BaseModel):
    success: bool
    data: CreateInterviewScheduleRequest | None
    confidence: float
    parseMethod: ParseMethod
    log: str
