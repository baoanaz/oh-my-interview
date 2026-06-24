"""文字 Interview 基础闭环测试"""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_interview_session_service
from app.core.errors import BusinessError
from app.db.base import Base
from app.db.session import build_session_factory, session_scope
from app.main import create_app
from app.models.resume import ResumeEntity
from app.repositories.interview_repository import (
    InterviewAnswerRepository,
    InterviewSessionRepository,
)
from app.repositories.resume_repository import ResumeRepository
from app.schemas.interview import CreateInterviewRequest, SubmitAnswerRequest
from app.services.interview_session_service import InterviewSessionService
from app.services.skill_service import SkillService


@pytest.fixture
def db_engine():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def db_session(db_engine) -> Session:
    session_factory = sessionmaker(bind=db_engine, expire_on_commit=False)
    with session_factory() as session:
        yield session


@pytest.fixture
def interview_service(db_session: Session) -> InterviewSessionService:
    return build_interview_service(db_session)


def build_interview_service(session: Session) -> InterviewSessionService:
    return InterviewSessionService(
        InterviewSessionRepository(session),
        InterviewAnswerRepository(session),
        ResumeRepository(session),
        SkillService(),
    )


def seed_resume(session: Session) -> ResumeEntity:
    resume = ResumeEntity(
        file_hash="resume_hash",
        original_filename="resume.pdf",
        file_size=1024,
        content_type="application/pdf",
        storage_key="resumes/resume.pdf",
        storage_url="local://resumes/resume.pdf",
        resume_text="候选人熟悉 Python、FastAPI、SQLAlchemy 和 Redis，有线上排障经验。",
        uploaded_at=datetime.now(UTC),
        last_accessed_at=datetime.now(UTC),
        access_count=1,
        analyze_status="COMPLETED",
    )
    session.add(resume)
    session.flush()
    return resume


def create_request(
    *,
    resume_id: int | None = None,
    force_create: bool = False,
) -> CreateInterviewRequest:
    return CreateInterviewRequest(
        resumeText="候选人熟悉 Python、FastAPI、SQLAlchemy 和 Redis。",
        resumeId=resume_id,
        forceCreate=force_create,
        questionCount=3,
        skillId="python-backend",
        difficulty="mid",
    )


class TestInterviewSessionService:
    def test_create_session_generates_questions_from_skill(
        self,
        interview_service: InterviewSessionService,
        db_session: Session,
    ) -> None:
        dto = interview_service.create_session(create_request())
        db_session.commit()

        assert dto.sessionId
        assert dto.totalQuestions == 3
        assert dto.currentQuestionIndex == 0
        assert dto.status == "CREATED"
        assert [question.questionIndex for question in dto.questions] == [0, 1, 2]
        assert dto.questions[0].type in {"PYTHON_BASIC", "DATABASE", "PROJECT"}

    def test_create_session_reuses_unfinished_session_for_resume(
        self,
        interview_service: InterviewSessionService,
        db_session: Session,
    ) -> None:
        resume = seed_resume(db_session)

        first = interview_service.create_session(create_request(resume_id=resume.id))
        second = interview_service.create_session(create_request(resume_id=resume.id))
        forced = interview_service.create_session(
            create_request(resume_id=resume.id, force_create=True)
        )
        db_session.commit()

        assert second.sessionId == first.sessionId
        assert forced.sessionId != first.sessionId

    def test_get_current_question_marks_session_in_progress(
        self,
        interview_service: InterviewSessionService,
        db_session: Session,
    ) -> None:
        dto = interview_service.create_session(create_request())
        db_session.commit()

        current = interview_service.get_current_question(dto.sessionId)
        db_session.commit()

        assert current.completed is False
        assert current.question is not None
        assert current.question.questionIndex == 0
        assert interview_service.get_session(dto.sessionId).status == "IN_PROGRESS"

    def test_save_answer_does_not_advance_current_index(
        self,
        interview_service: InterviewSessionService,
        db_session: Session,
    ) -> None:
        dto = interview_service.create_session(create_request())
        db_session.commit()

        interview_service.save_answer(
            SubmitAnswerRequest(
                sessionId=dto.sessionId,
                questionIndex=0,
                answer="暂存答案",
            )
        )
        db_session.commit()

        session = interview_service.get_session(dto.sessionId)
        assert session.currentQuestionIndex == 0
        assert session.questions[0].userAnswer == "暂存答案"

    def test_submit_answers_completes_session_and_generates_report(
        self,
        interview_service: InterviewSessionService,
        db_session: Session,
    ) -> None:
        dto = interview_service.create_session(create_request())
        db_session.commit()

        for index in range(3):
            response = interview_service.submit_answer(
                SubmitAnswerRequest(
                    sessionId=dto.sessionId,
                    questionIndex=index,
                    answer=f"第 {index + 1} 题回答，包含项目背景、技术动作和复盘结果。",
                )
            )
        db_session.commit()

        assert response.hasNextQuestion is False
        completed = interview_service.get_session(dto.sessionId)
        assert completed.status == "COMPLETED"
        detail = interview_service.get_interview_detail(dto.sessionId)
        assert detail.evaluateStatus == "PENDING"
        assert len(detail.answers) == 3

        report = interview_service.generate_report(dto.sessionId)
        db_session.commit()

        assert report.sessionId == dto.sessionId
        assert report.totalQuestions == 3
        assert report.overallScore >= 60
        evaluated = interview_service.get_interview_detail(dto.sessionId)
        assert evaluated.status == "EVALUATED"
        assert evaluated.evaluateStatus == "COMPLETED"
        assert evaluated.referenceAnswers

    def test_report_before_completion_returns_business_error(
        self,
        interview_service: InterviewSessionService,
        db_session: Session,
    ) -> None:
        dto = interview_service.create_session(create_request())
        db_session.commit()

        with pytest.raises(BusinessError) as exc_info:
            interview_service.generate_report(dto.sessionId)

        assert exc_info.value.code == 3007


def build_sqlite_session_factory() -> tuple[sessionmaker[Session], object]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return build_session_factory(engine), engine


class TestInterviewRouter:
    def test_interview_router_basic_flow(self) -> None:
        session_factory, engine = build_sqlite_session_factory()

        def override_service():
            with session_scope(session_factory) as session:
                yield build_interview_service(session)

        app = create_app()
        app.dependency_overrides[get_interview_session_service] = override_service
        client = TestClient(app)

        create_response = client.post(
            "/api/interview/sessions",
            json={
                "resumeText": "候选人熟悉 Python、FastAPI 和 Redis。",
                "questionCount": 3,
                "skillId": "python-backend",
                "difficulty": "mid",
            },
        )
        assert create_response.status_code == 200
        assert create_response.json()["code"] == 200
        session_id = create_response.json()["data"]["sessionId"]

        list_response = client.get("/api/interview/sessions")
        assert list_response.json()["code"] == 200
        assert list_response.json()["data"][0]["sessionId"] == session_id

        question_response = client.get(f"/api/interview/sessions/{session_id}/question")
        assert question_response.json()["code"] == 200
        assert question_response.json()["data"]["completed"] is False

        save_response = client.put(
            f"/api/interview/sessions/{session_id}/answers",
            json={"questionIndex": 0, "answer": "暂存答案"},
        )
        assert save_response.json()["code"] == 200

        for index in range(3):
            answer_response = client.post(
                f"/api/interview/sessions/{session_id}/answers",
                json={
                    "questionIndex": index,
                    "answer": f"第 {index + 1} 题回答，包含背景、动作、结果。",
                },
            )
            assert answer_response.json()["code"] == 200

        report_response = client.get(f"/api/interview/sessions/{session_id}/report")
        assert report_response.json()["code"] == 200
        assert report_response.json()["data"]["totalQuestions"] == 3

        detail_response = client.get(f"/api/interview/sessions/{session_id}/details")
        assert detail_response.json()["code"] == 200
        assert len(detail_response.json()["data"]["answers"]) == 3

        export_response = client.get(f"/api/interview/sessions/{session_id}/export")
        assert export_response.status_code == 200
        assert export_response.headers["content-type"] == "application/pdf"
        assert export_response.content.startswith(b"%PDF")

        delete_response = client.delete(f"/api/interview/sessions/{session_id}")
        assert delete_response.json()["code"] == 200
        assert client.get(f"/api/interview/sessions/{session_id}").json()["code"] == 3001

        app.dependency_overrides.clear()
        engine.dispose()
