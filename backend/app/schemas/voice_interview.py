"""语音面试 API DTO"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


VoiceSessionStatus = Literal["IN_PROGRESS", "PAUSED", "COMPLETED", "FAILED"]
VoiceInterviewPhase = Literal["INTRO", "TECH", "PROJECT", "HR", "COMPLETED"]
EvaluateStatus = Literal["PENDING", "PROCESSING", "COMPLETED", "FAILED"]


class CreateVoiceSessionRequest(BaseModel):
    roleType: str | None = None
    skillId: str = Field(default="java-backend", min_length=1)
    difficulty: str | None = "mid"
    customJdText: str | None = None
    resumeId: int | None = None
    introEnabled: bool | None = False
    techEnabled: bool | None = True
    projectEnabled: bool | None = True
    hrEnabled: bool | None = True
    plannedDuration: int | None = Field(default=30, ge=1, le=240)
    llmProvider: str | None = None


class VoiceSessionResponse(BaseModel):
    sessionId: int
    roleType: str
    currentPhase: VoiceInterviewPhase
    status: VoiceSessionStatus
    startTime: datetime
    plannedDuration: int
    webSocketUrl: str


class VoiceInterviewMessageDTO(BaseModel):
    id: int
    sessionId: int
    messageType: str
    phase: str | None = None
    userRecognizedText: str | None = None
    aiGeneratedText: str | None = None
    timestamp: datetime
    sequenceNum: int


class VoiceAnswerDetail(BaseModel):
    questionIndex: int
    question: str
    category: str
    userAnswer: str | None
    score: int
    feedback: str
    referenceAnswer: str | None = None
    keyPoints: list[str] | None = None


class VoiceEvaluationDetail(BaseModel):
    sessionId: int
    totalQuestions: int
    overallScore: int
    overallFeedback: str
    strengths: list[str]
    improvements: list[str]
    answers: list[VoiceAnswerDetail]


class VoiceEvaluationStatusResponse(BaseModel):
    evaluateStatus: EvaluateStatus | None = None
    evaluateError: str | None = None
    evaluation: VoiceEvaluationDetail | None = None


class VoiceSessionMeta(BaseModel):
    sessionId: int
    roleType: str
    status: VoiceSessionStatus
    currentPhase: VoiceInterviewPhase
    createdAt: datetime
    updatedAt: datetime
    actualDuration: int | None = None
    messageCount: int
    evaluateStatus: EvaluateStatus | None = None
    evaluateError: str | None = None


class PauseSessionRequest(BaseModel):
    reason: str | None = "user_initiated"
