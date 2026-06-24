"""文字面试 API DTO"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.skill import CategoryDTO


SessionStatus = Literal["CREATED", "IN_PROGRESS", "COMPLETED", "EVALUATED"]
EvaluateStatus = Literal["PENDING", "PROCESSING", "COMPLETED", "FAILED"]


class InterviewQuestionDTO(BaseModel):
    questionIndex: int
    question: str
    type: str
    category: str
    topicSummary: str | None = None
    userAnswer: str | None = None
    score: int | None = None
    feedback: str | None = None
    isFollowUp: bool = False
    parentQuestionIndex: int | None = None


class CreateInterviewRequest(BaseModel):
    resumeText: str | None = ""
    questionCount: int = Field(ge=3, le=20)
    resumeId: int | None = None
    forceCreate: bool | None = False
    llmProvider: str | None = None
    skillId: str = Field(min_length=1)
    difficulty: str | None = "mid"
    customCategories: list[CategoryDTO] | None = None
    jdText: str | None = None

    @field_validator("skillId")
    @classmethod
    def validate_skill_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("面试主题不能为空")
        return value.strip()


class InterviewSessionDTO(BaseModel):
    sessionId: str
    resumeText: str
    totalQuestions: int
    currentQuestionIndex: int
    questions: list[InterviewQuestionDTO]
    status: SessionStatus


class SubmitAnswerBody(BaseModel):
    questionIndex: int
    answer: str


class SubmitAnswerRequest(BaseModel):
    sessionId: str
    questionIndex: int
    answer: str


class SubmitAnswerResponse(BaseModel):
    hasNextQuestion: bool
    nextQuestion: InterviewQuestionDTO | None
    currentIndex: int
    totalQuestions: int


class CurrentQuestionResponse(BaseModel):
    completed: bool
    question: InterviewQuestionDTO | None = None
    message: str | None = None


class CategoryScore(BaseModel):
    category: str
    score: int
    questionCount: int


class QuestionEvaluation(BaseModel):
    questionIndex: int
    question: str
    category: str
    userAnswer: str | None
    score: int
    feedback: str


class ReferenceAnswer(BaseModel):
    questionIndex: int
    question: str
    referenceAnswer: str
    keyPoints: list[str]


class InterviewReportDTO(BaseModel):
    sessionId: str
    totalQuestions: int
    overallScore: int
    categoryScores: list[CategoryScore]
    questionDetails: list[QuestionEvaluation]
    overallFeedback: str
    strengths: list[str]
    improvements: list[str]
    referenceAnswers: list[ReferenceAnswer]


class SessionListItemDTO(BaseModel):
    sessionId: str
    skillId: str
    difficulty: str
    resumeId: int | None
    totalQuestions: int
    status: SessionStatus
    evaluateStatus: EvaluateStatus | None = None
    evaluateError: str | None = None
    overallScore: int | None = None
    createdAt: datetime
    completedAt: datetime | None = None


class AnswerDetailDTO(BaseModel):
    questionIndex: int
    question: str
    category: str | None
    userAnswer: str | None
    score: int | None
    feedback: str | None
    referenceAnswer: str | None = None
    keyPoints: list[str] | None = None
    answeredAt: datetime | None = None


class InterviewDetailDTO(BaseModel):
    id: int
    sessionId: str
    totalQuestions: int
    status: SessionStatus
    evaluateStatus: EvaluateStatus | None = None
    evaluateError: str | None = None
    overallScore: int | None = None
    overallFeedback: str | None = None
    createdAt: datetime
    completedAt: datetime | None = None
    questions: list[InterviewQuestionDTO] | None = None
    strengths: list[str] | None = None
    improvements: list[str] | None = None
    referenceAnswers: list[ReferenceAnswer] | None = None
    answers: list[AnswerDetailDTO]
