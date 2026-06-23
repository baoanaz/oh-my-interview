from fastapi import APIRouter

from app.core.config import get_settings
from app.core.response import Result, success
from app.schemas.skill import CategoryDTO, ParseJdRequest, SkillDTO
from app.services.skill_service import SkillService


router = APIRouter(prefix="/interview/skills", tags=["interview-skills"])
skill_service = SkillService(get_settings().resolved_skills_root())


@router.get("")
def list_skills() -> Result[list[SkillDTO]]:
    return success(skill_service.get_all_skills())


@router.get("/{skill_id}")
def get_skill(skill_id: str) -> Result[SkillDTO]:
    return success(skill_service.get_skill(skill_id))


@router.post("/parse-jd")
def parse_jd(request: ParseJdRequest) -> Result[list[CategoryDTO]]:
    return success(skill_service.parse_jd(request.jdText))
