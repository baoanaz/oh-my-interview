from typing import Literal

from pydantic import BaseModel, Field, field_validator


CategoryPriority = Literal["CORE", "NORMAL", "ALWAYS_ONE"]


class CategoryDTO(BaseModel):
    key: str
    label: str
    priority: CategoryPriority
    ref: str | None = None
    shared: bool = False


class CategoryListDTO(BaseModel):
    categories: list[CategoryDTO]


class DisplayDTO(BaseModel):
    icon: str
    gradient: str
    iconBg: str
    iconColor: str


class SkillDTO(BaseModel):
    id: str
    name: str
    description: str
    categories: list[CategoryDTO]
    isPreset: bool
    sourceJd: str | None
    persona: str | None = None
    display: DisplayDTO | None = None


class ParseJdRequest(BaseModel):
    jdText: str = Field(min_length=1)

    @field_validator("jdText")
    @classmethod
    def validate_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("JD 内容不能为空")
        return value
