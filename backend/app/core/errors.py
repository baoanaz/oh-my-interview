from enum import Enum
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.response import error


class ErrorCode(Enum):
    BAD_REQUEST = (400, "请求参数错误")
    NOT_FOUND = (404, "资源不存在")
    METHOD_NOT_ALLOWED = (405, "请求方法不支持")
    INTERNAL_ERROR = (500, "服务器内部错误")
    STORAGE_UPLOAD_FAILED = (4001, "文件上传失败")
    STORAGE_DOWNLOAD_FAILED = (4002, "文件下载失败")
    STORAGE_DELETE_FAILED = (4003, "文件删除失败")
    KNOWLEDGE_BASE_NOT_FOUND = (6001, "知识库不存在")
    KNOWLEDGE_BASE_PARSE_FAILED = (6002, "知识库文件解析失败")
    KNOWLEDGE_BASE_QUERY_FAILED = (6004, "知识库查询失败")
    KNOWLEDGE_BASE_DELETE_FAILED = (6005, "知识库删除失败")
    KNOWLEDGE_BASE_VECTORIZATION_FAILED = (6006, "知识库向量化失败")
    RESUME_NOT_FOUND = (6101, "简历不存在")
    RESUME_PARSE_FAILED = (6102, "简历解析失败")
    RESUME_ANALYSIS_FAILED = (6103, "简历分析失败")
    RESUME_ANALYSIS_NOT_FOUND = (6104, "简历分析结果不存在")
    EXPORT_PDF_FAILED = (6105, "导出 PDF 失败")
    INTERVIEW_SESSION_NOT_FOUND = (3001, "面试会话不存在")
    INTERVIEW_SESSION_EXPIRED = (3002, "面试会话已过期")
    INTERVIEW_QUESTION_NOT_FOUND = (3003, "面试问题不存在")
    INTERVIEW_ALREADY_COMPLETED = (3004, "面试已完成")
    INTERVIEW_EVALUATION_FAILED = (3005, "面试评估失败")
    INTERVIEW_QUESTION_GENERATION_FAILED = (3006, "面试问题生成失败")
    INTERVIEW_NOT_COMPLETED = (3007, "面试尚未完成")
    INTERVIEW_ANSWER_SAVE_FAILED = (3008, "面试答案保存失败")
    INTERVIEW_SCHEDULE_NOT_FOUND = (9001, "面试日程不存在")
    VOICE_SESSION_NOT_FOUND = (10001, "语音面试会话不存在")
    VOICE_EVALUATION_FAILED = (10004, "语音面试评估失败")
    VOICE_EVALUATION_NOT_FOUND = (10006, "语音面试评估结果不存在")
    AI_SERVICE_UNAVAILABLE = (7001, "AI服务暂时不可用，请稍后重试")
    AI_SERVICE_ERROR = (7003, "AI服务调用失败")
    PROVIDER_NOT_FOUND = (11001, "LLM Provider 不存在")
    PROVIDER_ALREADY_EXISTS = (11002, "LLM Provider 已存在")
    PROVIDER_CONFIG_READ_FAILED = (11004, "读取 Provider 配置失败")
    PROVIDER_CONFIG_WRITE_FAILED = (11005, "写入 Provider 配置失败")
    PROVIDER_TEST_FAILED = (11006, "Provider 连通性测试失败")
    PROVIDER_DEFAULT_CANNOT_DELETE = (11007, "默认 Provider 不可删除")
    VOICE_CONFIG_READ_FAILED = (11009, "读取语音服务配置失败")
    VOICE_CONFIG_WRITE_FAILED = (11010, "写入语音服务配置失败")
    VOICE_CONFIG_TEST_FAILED = (11011, "语音服务连通性测试失败")

    def __init__(self, code: int, message: str) -> None:
        self.code = code
        self.message = message


class BusinessError(RuntimeError):
    def __init__(self, error_code: ErrorCode | int, message: str | None = None) -> None:
        if isinstance(error_code, ErrorCode):
            self.code = error_code.code
            self.message = message or error_code.message
        else:
            self.code = error_code
            self.message = message or "系统繁忙，请稍后重试"
        super().__init__(self.message)


def _result_response(code: int, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=200,
        content=error(code, message).model_dump(mode="json"),
    )


def _validation_message(errors: list[dict[str, Any]]) -> str:
    messages: list[str] = []
    for item in errors:
        raw_loc = item.get("loc", ())
        loc = ".".join(str(part) for part in raw_loc if part != "body")
        msg = str(item.get("msg", ErrorCode.BAD_REQUEST.message))
        messages.append(f"{loc}: {msg}" if loc else msg)
    return ", ".join(messages) or ErrorCode.BAD_REQUEST.message


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(BusinessError)
    async def handle_business_error(
        request: Request,
        exc: BusinessError,
    ) -> JSONResponse:
        return _result_response(exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        return _result_response(ErrorCode.BAD_REQUEST.code, _validation_message(exc.errors()))

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(
        request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        if exc.status_code == 404:
            return _result_response(ErrorCode.NOT_FOUND.code, "API 接口不存在")
        if exc.status_code == 405:
            return _result_response(
                ErrorCode.METHOD_NOT_ALLOWED.code,
                f"请求方法不支持: {request.method}",
            )
        return _result_response(exc.status_code, str(exc.detail))

    @app.exception_handler(Exception)
    async def handle_unexpected_error(
        request: Request,
        exc: Exception,
    ) -> JSONResponse:
        return _result_response(ErrorCode.INTERNAL_ERROR.code, "系统繁忙，请稍后重试")
