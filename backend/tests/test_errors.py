from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_business_error_returns_http_200_result() -> None:
    response = client.get("/api/interview/skills/not-exists")

    assert response.status_code == 200
    assert response.json()["code"] == 400
    assert response.json()["data"] is None
    assert "not-exists" in response.json()["message"]


def test_not_found_returns_http_200_result() -> None:
    response = client.get("/api/not-found")

    assert response.status_code == 200
    assert response.json() == {
        "code": 404,
        "message": "API 接口不存在",
        "data": None,
    }


def test_method_not_allowed_returns_http_200_result() -> None:
    response = client.post("/api/health")

    assert response.status_code == 200
    assert response.json()["code"] == 405
    assert response.json()["data"] is None
    assert "请求方法不支持" in response.json()["message"]


def test_validation_error_returns_http_200_result() -> None:
    response = client.post("/api/interview/skills/parse-jd", json={})

    assert response.status_code == 200
    assert response.json()["code"] == 400
    assert response.json()["data"] is None
