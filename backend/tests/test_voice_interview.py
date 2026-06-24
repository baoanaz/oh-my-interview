"""Voice Interview 基础闭环测试"""

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_voice_interview_service
from app.db.base import Base
from app.db.session import build_session_factory, session_scope
from app.main import create_app
from app.models.voice_interview import VoiceInterviewSessionEntity
from app.repositories.voice_interview_repository import (
    VoiceInterviewEvaluationRepository,
    VoiceInterviewMessageRepository,
    VoiceInterviewSessionRepository,
)
from app.schemas.voice_interview import CreateVoiceSessionRequest
from app.services.voice_interview_service import VoiceInterviewService


def build_sqlite_session_factory() -> tuple[sessionmaker[Session], object]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return build_session_factory(engine), engine


def build_voice_service(session: Session) -> VoiceInterviewService:
    return VoiceInterviewService(
        VoiceInterviewSessionRepository(session),
        VoiceInterviewMessageRepository(session),
        VoiceInterviewEvaluationRepository(session),
    )


def test_voice_interview_model_contract() -> None:
    session_table = VoiceInterviewSessionEntity.__table__
    assert session_table.name == "voice_interview_sessions"
    assert session_table.c.id.primary_key is True
    assert session_table.c.role_type.nullable is False
    assert session_table.c.skill_id.type.length == 64
    assert session_table.c.current_phase.type.length == 20
    assert session_table.c.evaluate_status.type.length == 20


def test_voice_service_lifecycle_and_evaluation() -> None:
    session_factory, engine = build_sqlite_session_factory()
    with session_scope(session_factory) as db_session:
        service = build_voice_service(db_session)
        created = service.create_session(
            CreateVoiceSessionRequest(
                skillId="python-backend",
                difficulty="mid",
                introEnabled=False,
                techEnabled=True,
                projectEnabled=True,
                hrEnabled=False,
                plannedDuration=15,
            )
        )
        session_id = created.sessionId

        assert created.roleType == "python-backend"
        assert created.currentPhase == "TECH"
        assert created.status == "IN_PROGRESS"
        assert created.plannedDuration == 15
        assert created.webSocketUrl.endswith(f"/ws/voice-interview/{session_id}")

        service.save_message(
            session_id,
            user_text="我做过 FastAPI 项目，负责接口和数据库建模。",
            ai_text="请介绍一个你负责的 Python 后端项目。",
        )
        messages = service.get_messages(session_id)
        assert len(messages) == 1
        assert messages[0].sequenceNum == 1

        service.pause_session(session_id, "user_initiated")
        assert service.get_session(session_id).status == "PAUSED"

        resumed = service.resume_session(session_id)
        assert resumed.status == "IN_PROGRESS"

        service.end_session(session_id)
        ended = service.get_session(session_id)
        assert ended.status == "COMPLETED"
        assert ended.currentPhase == "COMPLETED"

        evaluation_status = service.get_evaluation_status(session_id)
        assert evaluation_status.evaluateStatus == "COMPLETED"
        assert evaluation_status.evaluation is not None
        assert evaluation_status.evaluation.totalQuestions == 1
        assert evaluation_status.evaluation.overallScore >= 60

        listed = service.get_all_sessions(user_id=None, status="COMPLETED")
        assert [item.sessionId for item in listed] == [session_id]

        service.delete_session(session_id)
        assert service.get_all_sessions(user_id=None, status=None) == []

    engine.dispose()


def test_voice_router_and_websocket_basic_flow() -> None:
    session_factory, engine = build_sqlite_session_factory()

    def override_service():
        with session_scope(session_factory) as session:
            yield build_voice_service(session)

    app = create_app()
    app.dependency_overrides[get_voice_interview_service] = override_service
    client = TestClient(app)

    create_response = client.post(
        "/api/voice-interview/sessions",
        json={
            "skillId": "python-backend",
            "difficulty": "mid",
            "introEnabled": False,
            "techEnabled": True,
            "projectEnabled": True,
            "hrEnabled": False,
            "plannedDuration": 15,
        },
    )
    assert create_response.json()["code"] == 200
    created = create_response.json()["data"]
    session_id = created["sessionId"]
    assert created["currentPhase"] == "TECH"
    assert created["status"] == "IN_PROGRESS"

    with client.websocket_connect(f"/ws/voice-interview/{session_id}") as websocket:
        welcome = websocket.receive_json()
        assert welcome["type"] == "control"
        assert welcome["action"] == "welcome"
        ready = websocket.receive_json()
        assert ready["action"] == "asr_ready"
        opening = websocket.receive_json()
        assert opening["type"] == "text"
        assert opening["final"] is True

        websocket.send_json(
            {
                "type": "control",
                "action": "submit",
                "data": {"text": "我负责 Python 后端接口和 SQLAlchemy 建模。"},
            }
        )
        subtitle = websocket.receive_json()
        assert subtitle["type"] == "subtitle"
        assert subtitle["isFinal"] is True
        answer = websocket.receive_json()
        assert answer["type"] == "text"
        assert answer["final"] is True

    messages_response = client.get(f"/api/voice-interview/sessions/{session_id}/messages")
    assert messages_response.json()["code"] == 200
    assert len(messages_response.json()["data"]) >= 2

    pause_response = client.put(
        f"/api/voice-interview/sessions/{session_id}/pause",
        json={"reason": "user_initiated"},
    )
    assert pause_response.json()["code"] == 200
    resume_response = client.put(f"/api/voice-interview/sessions/{session_id}/resume")
    assert resume_response.json()["code"] == 200
    assert resume_response.json()["data"]["status"] == "IN_PROGRESS"

    end_response = client.post(f"/api/voice-interview/sessions/{session_id}/end")
    assert end_response.json()["code"] == 200

    evaluation_response = client.get(
        f"/api/voice-interview/sessions/{session_id}/evaluation"
    )
    assert evaluation_response.json()["code"] == 200
    assert evaluation_response.json()["data"]["evaluateStatus"] == "COMPLETED"
    assert evaluation_response.json()["data"]["evaluation"]["totalQuestions"] >= 1

    list_response = client.get("/api/voice-interview/sessions", params={"status": "COMPLETED"})
    assert list_response.json()["code"] == 200
    assert [item["sessionId"] for item in list_response.json()["data"]] == [session_id]

    delete_response = client.delete(f"/api/voice-interview/sessions/{session_id}")
    assert delete_response.json()["code"] == 200
    assert client.get(f"/api/voice-interview/sessions/{session_id}").json()["code"] == 10001

    app.dependency_overrides.clear()
    engine.dispose()
