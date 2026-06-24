"""Interview Schedule 基础闭环测试"""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_interview_schedule_service
from app.core.errors import BusinessError
from app.db.base import Base
from app.db.session import build_session_factory, session_scope
from app.main import create_app
from app.models.interview_schedule import InterviewScheduleEntity
from app.repositories.interview_schedule_repository import InterviewScheduleRepository
from app.schemas.interview_schedule import (
    CreateInterviewScheduleRequest,
    ParseInterviewScheduleRequest,
)
from app.services.interview_schedule_service import InterviewScheduleService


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
def schedule_service(db_session: Session) -> InterviewScheduleService:
    return build_schedule_service(db_session)


def build_schedule_service(session: Session) -> InterviewScheduleService:
    return InterviewScheduleService(InterviewScheduleRepository(session))


def create_request(
    *,
    company_name: str = "字节跳动",
    position: str = "Python 后端工程师",
    interview_time: datetime | None = None,
) -> CreateInterviewScheduleRequest:
    return CreateInterviewScheduleRequest(
        companyName=company_name,
        position=position,
        interviewTime=interview_time or datetime(2026, 7, 1, 14, 30),
        interviewType="VIDEO",
        meetingLink="https://meeting.feishu.cn/example",
        roundNumber=2,
        interviewer="张三",
        notes="技术面",
    )


class TestInterviewScheduleParseService:
    def test_parse_feishu_invitation_with_rules(
        self,
        schedule_service: InterviewScheduleService,
    ) -> None:
        response = schedule_service.parse(
            ParseInterviewScheduleRequest(
                rawText=(
                    "公司：字节跳动\n"
                    "岗位：Python 后端工程师\n"
                    "时间：2026-07-01 14:30\n"
                    "飞书会议：https://meeting.feishu.cn/example\n"
                    "第二轮"
                ),
                source="feishu",
            )
        )

        assert response.success is True
        assert response.parseMethod == "rule"
        assert response.confidence == 0.95
        assert response.data is not None
        assert response.data.companyName == "字节跳动"
        assert response.data.position == "Python"
        assert response.data.interviewTime == datetime(2026, 7, 1, 14, 30)
        assert response.data.interviewType == "VIDEO"
        assert response.data.meetingLink == "https://meeting.feishu.cn/example"
        assert response.data.roundNumber == 2

    def test_parse_empty_text_returns_failure(
        self,
        schedule_service: InterviewScheduleService,
    ) -> None:
        response = schedule_service.parse(
            ParseInterviewScheduleRequest(rawText="   ", source="other")
        )

        assert response.success is False
        assert response.data is None
        assert response.confidence == 0.0
        assert response.parseMethod == "none"
        assert response.log == "输入文本为空"


class TestInterviewScheduleService:
    def test_create_update_list_status_and_delete(
        self,
        schedule_service: InterviewScheduleService,
        db_session: Session,
    ) -> None:
        created = schedule_service.create(create_request())
        db_session.commit()

        assert created.id is not None
        assert created.status == "PENDING"
        assert created.companyName == "字节跳动"
        assert created.roundNumber == 2

        filtered_by_status = schedule_service.get_all("PENDING", None, None)
        assert [item.id for item in filtered_by_status] == [created.id]

        updated = schedule_service.update(
            created.id,
            create_request(company_name="阿里巴巴", position="平台研发工程师"),
        )
        db_session.commit()
        assert updated.companyName == "阿里巴巴"
        assert updated.position == "平台研发工程师"
        assert updated.status == "PENDING"

        completed = schedule_service.update_status(created.id, "COMPLETED")
        db_session.commit()
        assert completed.status == "COMPLETED"

        start = datetime(2026, 7, 1, 0, 0)
        end = datetime(2026, 7, 2, 0, 0)
        filtered_by_time = schedule_service.get_all(None, start, end)
        assert [item.id for item in filtered_by_time] == [created.id]

        schedule_service.delete(created.id)
        db_session.commit()

        with pytest.raises(BusinessError) as exc_info:
            schedule_service.get_by_id(created.id)
        assert exc_info.value.code == 9001

    def test_update_expired_interviews_marks_pending_cancelled(
        self,
        schedule_service: InterviewScheduleService,
        db_session: Session,
    ) -> None:
        now = datetime.now(UTC)
        past = schedule_service.create(
            create_request(company_name="过期公司", interview_time=now - timedelta(hours=1))
        )
        future = schedule_service.create(
            create_request(company_name="未来公司", interview_time=now + timedelta(hours=1))
        )
        db_session.commit()

        updated_count = schedule_service.update_expired_interviews(now)
        db_session.commit()

        assert updated_count == 1
        assert schedule_service.get_by_id(past.id).status == "CANCELLED"
        assert schedule_service.get_by_id(future.id).status == "PENDING"

    def test_missing_schedule_raises_business_error(
        self,
        schedule_service: InterviewScheduleService,
    ) -> None:
        with pytest.raises(BusinessError) as exc_info:
            schedule_service.get_by_id(9999)

        assert exc_info.value.code == 9001


def build_sqlite_session_factory() -> tuple[sessionmaker[Session], object]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return build_session_factory(engine), engine


class TestInterviewScheduleRouter:
    def test_interview_schedule_router_basic_flow(self) -> None:
        session_factory, engine = build_sqlite_session_factory()

        def override_service():
            with session_scope(session_factory) as session:
                yield build_schedule_service(session)

        app = create_app()
        app.dependency_overrides[get_interview_schedule_service] = override_service
        client = TestClient(app)

        parse_response = client.post(
            "/api/interview-schedule/parse",
            json={
                "rawText": (
                    "公司：字节跳动\n"
                    "岗位：Python 后端工程师\n"
                    "时间：2026-07-01 14:30\n"
                    "飞书会议：https://meeting.feishu.cn/example\n"
                    "第二轮"
                ),
                "source": "feishu",
            },
        )
        assert parse_response.json()["code"] == 200
        assert parse_response.json()["data"]["success"] is True

        create_response = client.post(
            "/api/interview-schedule",
            json={
                "companyName": "字节跳动",
                "position": "Python 后端工程师",
                "interviewTime": "2026-07-01T14:30:00",
                "interviewType": "VIDEO",
                "meetingLink": "https://meeting.feishu.cn/example",
                "roundNumber": 2,
                "interviewer": "张三",
                "notes": "技术面",
            },
        )
        assert create_response.json()["code"] == 200
        created = create_response.json()["data"]
        schedule_id = created["id"]
        assert created["status"] == "PENDING"

        list_response = client.get("/api/interview-schedule", params={"status": "PENDING"})
        assert list_response.json()["code"] == 200
        assert [item["id"] for item in list_response.json()["data"]] == [schedule_id]

        detail_response = client.get(f"/api/interview-schedule/{schedule_id}")
        assert detail_response.json()["code"] == 200
        assert detail_response.json()["data"]["companyName"] == "字节跳动"

        status_response = client.patch(
            f"/api/interview-schedule/{schedule_id}/status",
            params={"status": "COMPLETED"},
        )
        assert status_response.json()["code"] == 200
        assert status_response.json()["data"]["status"] == "COMPLETED"

        update_response = client.put(
            f"/api/interview-schedule/{schedule_id}",
            json={
                "companyName": "阿里巴巴",
                "position": "平台研发工程师",
                "interviewTime": "2026-07-01T15:00:00",
                "interviewType": "VIDEO",
                "roundNumber": 3,
            },
        )
        assert update_response.json()["code"] == 200
        assert update_response.json()["data"]["companyName"] == "阿里巴巴"
        assert update_response.json()["data"]["status"] == "COMPLETED"

        delete_response = client.delete(f"/api/interview-schedule/{schedule_id}")
        assert delete_response.json()["code"] == 200
        assert client.get(f"/api/interview-schedule/{schedule_id}").json()["code"] == 9001

        app.dependency_overrides.clear()
        engine.dispose()


def test_interview_schedule_model_contract() -> None:
    table = InterviewScheduleEntity.__table__
    assert table.name == "interview_schedule"
    assert table.c.id.primary_key is True
    assert table.c.company_name.nullable is False
    assert table.c.position.nullable is False
    assert table.c.interview_time.nullable is False
    assert table.c.status.nullable is False
