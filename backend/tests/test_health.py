from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_health_returns_result_payload() -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "code": 200,
        "message": "success",
        "data": {"status": "ok"},
    }
