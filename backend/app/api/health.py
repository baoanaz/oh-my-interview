from fastapi import APIRouter

from app.core.response import Result, success


router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
def health() -> Result[dict[str, str]]:
    return success({"status": "ok"})
