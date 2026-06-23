"""Resume 模块测试"""

from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_resume_service
from app.core.config import Settings
from app.core.errors import BusinessError, ErrorCode
from app.db.base import Base
from app.db.session import build_session_factory, session_scope
from app.infrastructure.file_services import LocalFileStorageService
from app.main import create_app
from app.models.resume import ResumeAnalysisEntity, ResumeEntity
from app.repositories.resume_repository import ResumeAnalysisRepository, ResumeRepository
from app.services.resume_service import ResumeService


@pytest.fixture
def db_engine():
    """创建内存数据库引擎"""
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
def db_session(db_engine):
    """创建内存数据库会话"""
    session_factory = sessionmaker(bind=db_engine, expire_on_commit=False)
    with session_factory() as session:
        yield session


@pytest.fixture
def tmp_storage(tmp_path):
    """创建临时存储目录"""
    return LocalFileStorageService(tmp_path / "resumes")


@pytest.fixture
def resume_service(db_session, tmp_storage):
    """创建 ResumeService 实例"""
    return ResumeService(
        ResumeRepository(db_session),
        ResumeAnalysisRepository(db_session),
        storage_service=tmp_storage,
        chat_client=None,  # 不测试真实 LLM 调用
        runtime_config_provider=None,
        settings=Settings(),
    )


class TestResumeRepository:
    """测试 Resume 仓储"""

    def test_save_and_find_by_id(self, db_session):
        repo = ResumeRepository(db_session)
        resume = ResumeEntity(
            file_hash="abc123",
            original_filename="test.pdf",
            file_size=1024,
            content_type="application/pdf",
            storage_key="resumes/test.pdf",
            storage_url="local://resumes/test.pdf",
            resume_text="测试简历内容",
            uploaded_at=datetime.utcnow(),
            last_accessed_at=datetime.utcnow(),
            access_count=1,
            analyze_status="PENDING",
        )
        saved = repo.save(resume)
        assert saved.id is not None

        found = repo.find_by_id(saved.id)
        assert found is not None
        assert found.file_hash == "abc123"
        assert found.original_filename == "test.pdf"

    def test_find_by_hash(self, db_session):
        repo = ResumeRepository(db_session)
        resume = ResumeEntity(
            file_hash="unique_hash_456",
            original_filename="resume.docx",
            file_size=2048,
            content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            storage_key="resumes/resume.docx",
            storage_url="local://resumes/resume.docx",
            resume_text="另一份简历",
            uploaded_at=datetime.utcnow(),
            last_accessed_at=datetime.utcnow(),
            access_count=1,
            analyze_status="PENDING",
        )
        repo.save(resume)

        found = repo.find_by_hash("unique_hash_456")
        assert found is not None
        assert found.original_filename == "resume.docx"

        not_found = repo.find_by_hash("nonexistent_hash")
        assert not_found is None

    def test_list_all(self, db_session):
        repo = ResumeRepository(db_session)
        for i in range(3):
            resume = ResumeEntity(
                file_hash=f"hash_{i}",
                original_filename=f"resume_{i}.pdf",
                file_size=1000 + i,
                content_type="application/pdf",
                storage_key=f"resumes/resume_{i}.pdf",
                storage_url=f"local://resumes/resume_{i}.pdf",
                resume_text=f"简历内容 {i}",
                uploaded_at=datetime.utcnow(),
                last_accessed_at=datetime.utcnow(),
                access_count=1,
                analyze_status="PENDING",
            )
            repo.save(resume)

        all_resumes = repo.list_all()
        assert len(all_resumes) == 3

    def test_delete(self, db_session):
        repo = ResumeRepository(db_session)
        resume = ResumeEntity(
            file_hash="to_delete",
            original_filename="delete.pdf",
            file_size=500,
            content_type="application/pdf",
            storage_key="resumes/delete.pdf",
            storage_url="local://resumes/delete.pdf",
            resume_text="待删除",
            uploaded_at=datetime.utcnow(),
            last_accessed_at=datetime.utcnow(),
            access_count=1,
            analyze_status="PENDING",
        )
        saved = repo.save(resume)
        resume_id = saved.id

        deleted = repo.delete(resume_id)
        assert deleted is True

        found = repo.find_by_id(resume_id)
        assert found is None

        not_deleted = repo.delete(9999)
        assert not_deleted is False


class TestResumeAnalysisRepository:
    """测试 ResumeAnalysis 仓储"""

    def test_save_and_find_by_resume_id(self, db_session):
        resume_repo = ResumeRepository(db_session)
        analysis_repo = ResumeAnalysisRepository(db_session)

        resume = ResumeEntity(
            file_hash="analysis_test",
            original_filename="test.pdf",
            file_size=1000,
            content_type="application/pdf",
            storage_key="resumes/test.pdf",
            storage_url="local://resumes/test.pdf",
            resume_text="测试",
            uploaded_at=datetime.utcnow(),
            last_accessed_at=datetime.utcnow(),
            access_count=1,
            analyze_status="COMPLETED",
        )
        saved_resume = resume_repo.save(resume)

        analysis = ResumeAnalysisEntity(
            resume_id=saved_resume.id,
            overall_score=85,
            content_score=20,
            structure_score=18,
            skill_match_score=22,
            expression_score=13,
            project_score=12,
            summary="简历整体质量较好",
            strengths_json='["技术栈丰富", "项目经验丰富"]',
            suggestions_json='[{"category": "格式", "priority": "中", "issue": "排版", "recommendation": "优化"}]',
            analyzed_at=datetime.utcnow(),
        )
        saved_analysis = analysis_repo.save(analysis)
        assert saved_analysis.id is not None

        found = analysis_repo.find_latest_by_resume_id(saved_resume.id)
        assert found is not None
        assert found.overall_score == 85
        assert found.summary == "简历整体质量较好"

    def test_list_by_resume_id(self, db_session):
        resume_repo = ResumeRepository(db_session)
        analysis_repo = ResumeAnalysisRepository(db_session)

        resume = ResumeEntity(
            file_hash="multi_analysis",
            original_filename="multi.pdf",
            file_size=1000,
            content_type="application/pdf",
            storage_key="resumes/multi.pdf",
            storage_url="local://resumes/multi.pdf",
            resume_text="多次分析",
            uploaded_at=datetime.utcnow(),
            last_accessed_at=datetime.utcnow(),
            access_count=1,
            analyze_status="COMPLETED",
        )
        saved_resume = resume_repo.save(resume)

        for i in range(3):
            analysis = ResumeAnalysisEntity(
                resume_id=saved_resume.id,
                overall_score=80 + i,
                content_score=20,
                structure_score=18,
                skill_match_score=22,
                expression_score=13,
                project_score=12,
                summary=f"分析 {i}",
                strengths_json="[]",
                suggestions_json="[]",
                analyzed_at=datetime.utcnow(),
            )
            analysis_repo.save(analysis)

        analyses = analysis_repo.list_by_resume_id(saved_resume.id)
        assert len(analyses) == 3


class TestResumeService:
    """测试 Resume 服务"""

    def test_upload_and_analyze_success(self, resume_service, db_session):
        content = "这是一份测试简历的内容".encode("utf-8")
        result = resume_service.upload_and_analyze(
            filename="test_resume.txt",
            content_type="text/plain",
            content=content,
        )

        assert result.duplicate is False
        assert result.resume["filename"] == "test_resume.txt"
        assert result.resume["analyzeStatus"] == "FAILED"  # 没有配置 LLM，状态为 FAILED
        assert "fileKey" in result.storage
        assert "fileUrl" in result.storage

        # 验证数据库中有记录
        repo = ResumeRepository(db_session)
        all_resumes = repo.list_all()
        assert len(all_resumes) == 1
        assert all_resumes[0].original_filename == "test_resume.txt"

    def test_upload_duplicate_detection(self, resume_service, db_session):
        content = "重复的简历内容".encode("utf-8")

        # 第一次上传
        result1 = resume_service.upload_and_analyze(
            filename="resume1.txt",
            content_type="text/plain",
            content=content,
        )
        assert result1.duplicate is False

        # 第二次上传相同内容
        result2 = resume_service.upload_and_analyze(
            filename="resume2.txt",  # 文件名不同但内容相同
            content_type="text/plain",
            content=content,
        )
        assert result2.duplicate is True
        # 没有分析结果时 message 为 None
        assert result2.analysis is None

        # 验证数据库中只有一条记录
        repo = ResumeRepository(db_session)
        all_resumes = repo.list_all()
        assert len(all_resumes) == 1

    def test_list_resumes(self, resume_service, db_session):
        # 上传多份简历
        for i in range(3):
            resume_service.upload_and_analyze(
                filename=f"resume_{i}.txt",
                content_type="text/plain",
                content=f"简历内容 {i}".encode("utf-8"),
            )

        items = resume_service.list_resumes()
        assert len(items) == 3
        assert all(item.filename.startswith("resume_") for item in items)

    def test_get_resume_detail(self, resume_service, db_session):
        result = resume_service.upload_and_analyze(
            filename="detail.txt",
            content_type="text/plain",
            content="详细简历内容".encode("utf-8"),
        )
        resume_id = result.resume["id"]

        detail = resume_service.get_resume_detail(resume_id)
        assert detail.id == resume_id
        assert detail.filename == "detail.txt"
        assert detail.resumeText == "详细简历内容"
        assert detail.accessCount == 2  # 上传时 access_count=1，get_detail 又 +1

        # 再次获取，访问次数应该增加
        detail2 = resume_service.get_resume_detail(resume_id)
        assert detail2.accessCount == 3

    def test_get_resume_detail_not_found(self, resume_service):
        with pytest.raises(BusinessError) as exc_info:
            resume_service.get_resume_detail(9999)
        assert exc_info.value.code == ErrorCode.RESUME_NOT_FOUND.value[0]

    def test_delete_resume(self, resume_service, db_session):
        result = resume_service.upload_and_analyze(
            filename="to_delete.txt",
            content_type="text/plain",
            content="待删除简历".encode("utf-8"),
        )
        resume_id = result.resume["id"]

        resume_service.delete_resume(resume_id)

        # 验证已删除
        repo = ResumeRepository(db_session)
        found = repo.find_by_id(resume_id)
        assert found is None

    def test_delete_resume_not_found(self, resume_service):
        with pytest.raises(BusinessError) as exc_info:
            resume_service.delete_resume(9999)
        assert exc_info.value.code == ErrorCode.RESUME_NOT_FOUND.value[0]

    def test_reanalyze(self, resume_service, db_session):
        result = resume_service.upload_and_analyze(
            filename="reanalyze.txt",
            content_type="text/plain",
            content="重新分析简历".encode("utf-8"),
        )
        resume_id = result.resume["id"]

        # 重新分析（没有配置 LLM，所以会失败）
        resume_service.reanalyze(resume_id)

        # 验证状态
        repo = ResumeRepository(db_session)
        resume = repo.find_by_id(resume_id)
        assert resume.analyze_status == "FAILED"  # 没有 LLM 配置

    def test_reanalyze_not_found(self, resume_service):
        with pytest.raises(BusinessError) as exc_info:
            resume_service.reanalyze(9999)
        assert exc_info.value.code == ErrorCode.RESUME_NOT_FOUND.value[0]


class TestResumeRouter:
    """测试 Resume Router"""

    @pytest.fixture
    def client(self, db_engine, tmp_storage):
        """创建测试客户端"""
        session_factory = build_session_factory(db_engine)

        def override_get_resume_service():
            with session_scope(session_factory) as session:
                yield ResumeService(
                    ResumeRepository(session),
                    ResumeAnalysisRepository(session),
                    storage_service=tmp_storage,
                    chat_client=None,
                    runtime_config_provider=None,
                    settings=Settings(),
                )

        app = create_app()
        app.dependency_overrides[get_resume_service] = override_get_resume_service

        with TestClient(app) as test_client:
            yield test_client

        app.dependency_overrides.clear()

    def test_upload_endpoint(self, client):
        response = client.post(
            "/api/resumes/upload",
            files={"file": ("test.txt", "测试简历内容".encode("utf-8"), "text/plain")},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["code"] == 200
        assert data["data"]["duplicate"] is False
        assert data["data"]["resume"]["filename"] == "test.txt"

    def test_list_endpoint(self, client):
        # 先上传一份
        client.post(
            "/api/resumes/upload",
            files={"file": ("list.txt", "列表测试".encode("utf-8"), "text/plain")},
        )

        response = client.get("/api/resumes")
        assert response.status_code == 200
        data = response.json()
        assert data["code"] == 200
        assert len(data["data"]) == 1

    def test_detail_endpoint(self, client):
        # 上传并获取 ID
        upload_resp = client.post(
            "/api/resumes/upload",
            files={"file": ("detail.txt", "详情测试".encode("utf-8"), "text/plain")},
        )
        resume_id = upload_resp.json()["data"]["resume"]["id"]

        response = client.get(f"/api/resumes/{resume_id}/detail")
        assert response.status_code == 200
        data = response.json()
        assert data["code"] == 200
        assert data["data"]["filename"] == "detail.txt"

    def test_delete_endpoint(self, client):
        # 上传并获取 ID
        upload_resp = client.post(
            "/api/resumes/upload",
            files={"file": ("delete.txt", "删除测试".encode("utf-8"), "text/plain")},
        )
        resume_id = upload_resp.json()["data"]["resume"]["id"]

        response = client.delete(f"/api/resumes/{resume_id}")
        assert response.status_code == 200
        assert response.json()["code"] == 200

        # 验证已删除
        detail_resp = client.get(f"/api/resumes/{resume_id}/detail")
        assert detail_resp.json()["code"] == 6101  # RESUME_NOT_FOUND

    def test_health_endpoint(self, client):
        response = client.get("/api/resumes/health")
        assert response.status_code == 200
        data = response.json()
        assert data["code"] == 200
        assert data["data"]["status"] == "UP"
