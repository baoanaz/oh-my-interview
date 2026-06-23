from app.core.response import error, success


def test_success_uses_frontend_result_contract() -> None:
    result = success({"status": "ok"})

    assert result.model_dump() == {
        "code": 200,
        "message": "success",
        "data": {"status": "ok"},
    }


def test_success_allows_empty_data() -> None:
    result = success()

    assert result.model_dump() == {
        "code": 200,
        "message": "success",
        "data": None,
    }


def test_error_uses_result_payload_instead_of_http_error() -> None:
    result = error(400, "bad request")

    assert result.model_dump() == {
        "code": 400,
        "message": "bad request",
        "data": None,
    }
