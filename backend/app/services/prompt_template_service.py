from pathlib import Path
from typing import Mapping

from app.core.config import get_settings
from app.core.errors import BusinessError, ErrorCode


class PromptTemplateService:
    def __init__(self, prompts_root: Path | None = None) -> None:
        self.prompts_root = prompts_root or get_settings().resolved_prompts_root()

    def render(self, template_name: str, variables: Mapping[str, str]) -> str:
        template_path = self.prompts_root / template_name
        if not template_path.exists() or not template_path.is_file():
            raise BusinessError(
                ErrorCode.INTERNAL_ERROR,
                f"Prompt 模板不存在: {template_path}",
            )

        try:
            content = template_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise BusinessError(
                ErrorCode.INTERNAL_ERROR,
                f"读取 Prompt 模板失败: {template_path}",
            ) from exc

        for key, value in variables.items():
            content = content.replace("{" + key + "}", value)
        return content
