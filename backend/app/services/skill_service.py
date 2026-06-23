import re
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from app.ai.openai_compatible import OpenAICompatibleChatClient
from app.ai.structured_output import StructuredOutputInvoker
from app.core.config import get_settings
from app.core.errors import BusinessError, ErrorCode
from app.core.prompt_security import DATA_BOUNDARY_INSTRUCTION, PromptSanitizer
from app.schemas.skill import CategoryDTO, CategoryListDTO, DisplayDTO, SkillDTO
from app.services.llm_provider_service import LlmProviderService
from app.services.prompt_template_service import PromptTemplateService


class SkillService:
    CUSTOM_SKILL_ID = "custom"
    MIN_JD_LENGTH = 50
    MAX_CATEGORY_LABEL_LENGTH = 50
    MAX_CATEGORY_KEY_LENGTH = 50
    MAX_REFERENCE_SECTION_CHARS = 12000
    MAX_EVALUATION_REFERENCE_SECTION_CHARS = 6000
    MAX_SINGLE_REFERENCE_CHARS = 3000
    SKILL_META_FILE = "skill.meta.yml"
    FRONT_MATTER_PATTERN = re.compile(r"(?s)^---\s*\n(.*?)\n---\s*\n?(.*)$")
    SAFE_REFERENCE_PATTERN = re.compile(r"^[a-zA-Z0-9._/-]+$")

    def __init__(
        self,
        skills_root: Path | None = None,
        call_model: Callable[[str, str], str] | None = None,
        prompt_template_service: PromptTemplateService | None = None,
        prompt_sanitizer: PromptSanitizer | None = None,
        structured_output_invoker: StructuredOutputInvoker | None = None,
        llm_provider_service: LlmProviderService | None = None,
        chat_client: OpenAICompatibleChatClient | None = None,
    ) -> None:
        settings = get_settings()
        self.skills_root = skills_root or get_settings().resolved_skills_root()
        self._reference_cache: dict[Path, str] = {}
        self._skills = self._load_preset_skills()
        self._category_ref_index = self._build_category_ref_index()
        self._prompt_template_service = prompt_template_service or PromptTemplateService()
        self._prompt_sanitizer = prompt_sanitizer or PromptSanitizer()
        self._structured_output_invoker = structured_output_invoker or StructuredOutputInvoker()
        self._llm_provider_service = llm_provider_service or LlmProviderService(
            settings.resolved_application_yml()
        )
        self._chat_client = chat_client or OpenAICompatibleChatClient()
        self._call_model = call_model or self._call_default_chat_model

    def get_all_skills(self) -> list[SkillDTO]:
        return [self._skills[skill_id] for skill_id in sorted(self._skills)]

    def get_skill(self, skill_id: str) -> SkillDTO:
        skill = self._skills.get(skill_id)
        if skill is None:
            raise BusinessError(ErrorCode.BAD_REQUEST, f"未找到面试主题: {skill_id}")
        return skill

    def parse_jd(self, jd_text: str) -> list[CategoryDTO]:
        normalized = jd_text.strip()
        if len(normalized) < self.MIN_JD_LENGTH:
            raise BusinessError(
                ErrorCode.BAD_REQUEST,
                f"JD 内容太少（至少 {self.MIN_JD_LENGTH} 字），请补充后重试",
            )

        system_prompt = self._prompt_template_service.render(
            "jd-parse-system.st",
            {"referenceFileList": self.build_reference_file_list()},
        )
        sanitized_jd = self._prompt_sanitizer.sanitize(normalized) or ""
        user_prompt = (
            DATA_BOUNDARY_INSTRUCTION
            + "\n职位描述：\n"
            + self._prompt_sanitizer.wrap_with_delimiters("jd", sanitized_jd)
        )
        result = self._structured_output_invoker.invoke(
            call_model=self._call_model,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            output_model=CategoryListDTO,
            error_prefix="JD 解析失败：",
            log_context="JD 解析",
            error_code=ErrorCode.AI_SERVICE_ERROR,
        )
        if not result.categories:
            raise BusinessError(ErrorCode.AI_SERVICE_ERROR, "JD 解析结果为空，请重试")
        return self._normalize_parsed_categories(result.categories)

    def _normalize_parsed_categories(self, categories: list[CategoryDTO]) -> list[CategoryDTO]:
        normalized: list[CategoryDTO] = []
        for category in categories:
            safe_key = self._sanitize_category_key(category.key)
            safe_label = self._sanitize_category_label(category.label)
            ref_mapping = self._category_ref_index.get(safe_key)
            if ref_mapping is not None:
                normalized.append(
                    CategoryDTO(
                        key=safe_key,
                        label=safe_label,
                        priority=category.priority,
                        ref=str(ref_mapping["ref"]),
                        shared=bool(ref_mapping["shared"]),
                    )
                )
                continue

            safe_ref = (
                category.ref
                if category.ref and self._is_safe_reference_path(category.ref)
                else None
            )
            normalized.append(
                CategoryDTO(
                    key=safe_key,
                    label=safe_label,
                    priority=category.priority,
                    ref=safe_ref,
                    shared=bool(category.shared) if safe_ref else False,
                )
            )
        return normalized

    def build_custom_skill(self, custom_categories: list[CategoryDTO], jd_text: str) -> SkillDTO:
        categories: list[CategoryDTO] = []
        for category in custom_categories:
            if not category.key or not category.label:
                continue
            safe_key = self._sanitize_category_key(category.key)
            safe_label = self._sanitize_category_label(category.label)
            ref_mapping = self._category_ref_index.get(safe_key)
            if ref_mapping is not None:
                categories.append(
                    CategoryDTO(
                        key=safe_key,
                        label=safe_label,
                        priority=category.priority,
                        ref=ref_mapping["ref"],
                        shared=bool(ref_mapping["shared"]),
                    )
                )
                continue
            categories.append(
                CategoryDTO(
                    key=safe_key,
                    label=safe_label,
                    priority=category.priority,
                    ref=category.ref,
                    shared=category.shared,
                )
            )

        return SkillDTO(
            id=self.CUSTOM_SKILL_ID,
            name="自定义面试（JD 解析）",
            description="基于职位描述提取的面试方向",
            categories=categories,
            isPreset=False,
            sourceJd=jd_text,
            persona=None,
            display=None,
        )

    def calculate_allocation(self, skill_id: str, total_questions: int) -> dict[str, int]:
        return self.calculate_allocation_for_categories(
            self.get_skill(skill_id).categories,
            total_questions,
        )

    def calculate_allocation_for_categories(
        self,
        categories: list[CategoryDTO],
        total_questions: int,
    ) -> dict[str, int]:
        always_one_categories = [category for category in categories if category.priority == "ALWAYS_ONE"]
        core_categories = [category for category in categories if category.priority == "CORE"]
        normal_categories = [
            category for category in categories
            if category.priority not in {"ALWAYS_ONE", "CORE"}
        ]

        allocation: dict[str, int] = {}
        remaining = max(total_questions, 0)

        for category in always_one_categories:
            if remaining <= 0:
                break
            allocation[category.key] = 1
            remaining -= 1

        for category in core_categories:
            if remaining <= 0:
                break
            allocation[category.key] = 1
            remaining -= 1

        for category in normal_categories:
            if remaining <= 0:
                break
            allocation[category.key] = 1
            remaining -= 1

        while remaining > 0:
            distributed = False
            for category in core_categories:
                if remaining <= 0:
                    break
                allocation[category.key] = allocation.get(category.key, 0) + 1
                remaining -= 1
                distributed = True
            for category in normal_categories:
                if remaining <= 0:
                    break
                allocation[category.key] = allocation.get(category.key, 0) + 1
                remaining -= 1
                distributed = True
            if not distributed:
                break

        for category in core_categories:
            allocation.setdefault(category.key, 0)
        for category in normal_categories:
            allocation.setdefault(category.key, 0)

        return allocation

    def build_allocation_description(
        self,
        allocation: dict[str, int],
        categories: list[CategoryDTO],
    ) -> str:
        lines: list[str] = []
        for category in categories:
            count = allocation.get(category.key, 0)
            if count > 0:
                lines.append(f"| {category.label} | {count} 题 | {category.priority} |")
        return "\n".join(lines) + ("\n" if lines else "")

    def build_reference_section(self, skill: SkillDTO, allocation: dict[str, int]) -> str:
        return self._build_reference_section_internal(
            skill,
            lambda category: allocation.get(category.key, 0) > 0,
            self.MAX_REFERENCE_SECTION_CHARS,
        )

    def build_evaluation_reference_section(self, skill_id: str) -> str:
        return self._build_reference_section_internal(
            self.get_skill(skill_id),
            lambda category: True,
            self.MAX_EVALUATION_REFERENCE_SECTION_CHARS,
        )

    def build_evaluation_reference_section_safe(self, skill_id: str | None) -> str:
        if not skill_id or not skill_id.strip():
            return ""
        try:
            return self.build_evaluation_reference_section(skill_id)
        except Exception:
            return ""

    def build_reference_file_list(self) -> str:
        rows: OrderedDict[str, str] = OrderedDict()
        for skill in self.get_all_skills():
            for category in skill.categories:
                if not category.ref:
                    continue
                rows.setdefault(
                    category.ref,
                    f"| {category.ref} | {'shared' if category.shared else 'skill-local'} | "
                    f"{skill.name} | {category.label} |\n",
                )

        if not rows:
            return "（无可用参考文件）"

        return (
            "| 文件名 | 范围 | 来源 Skill | 覆盖内容 |\n"
            "|--------|------|-------------|----------|\n"
            + "".join(rows.values())
        )

    def _load_preset_skills(self) -> dict[str, SkillDTO]:
        if not self.skills_root.exists():
            raise BusinessError(
                ErrorCode.INTERNAL_ERROR,
                f"Skill 资源目录不存在: {self.skills_root}",
            )

        skills: dict[str, SkillDTO] = {}
        for skill_dir in sorted(path for path in self.skills_root.iterdir() if path.is_dir()):
            skill_id = skill_dir.name
            if skill_id == "_shared":
                continue
            skill_file = skill_dir / "SKILL.md"
            if not skill_file.exists():
                continue

            skill = self._parse_skill(skill_id, skill_file)
            if skill.name:
                skills[skill_id] = skill

        return skills

    def _call_default_chat_model(self, system_prompt: str, user_prompt: str) -> str:
        runtime_config = self._llm_provider_service.get_runtime_config()
        return self._chat_client.chat(runtime_config, system_prompt, user_prompt)

    def _build_category_ref_index(self) -> dict[str, dict[str, str | bool]]:
        index: dict[str, dict[str, str | bool]] = {}
        for skill in self._skills.values():
            for category in skill.categories:
                if category.ref and category.key and category.key not in index:
                    index[category.key] = {
                        "ref": category.ref,
                        "shared": category.shared,
                        "source_skill_id": skill.id,
                    }
        return index

    def _parse_skill(self, skill_id: str, skill_file: Path) -> SkillDTO:
        markdown = self._read_text(skill_file)
        front_matter, persona = self._split_front_matter(markdown, skill_file)
        meta = self._load_skill_meta(skill_file.parent)

        name = self._string_value(front_matter.get("name"))
        description = self._string_value(front_matter.get("description"))
        display_name = self._string_value(meta.get("displayName"))
        display = self._parse_display(meta.get("display"))
        categories = self._parse_categories(meta.get("categories"))

        try:
            return SkillDTO(
                id=skill_id,
                name=display_name or name,
                description=description,
                categories=categories,
                isPreset=True,
                sourceJd=None,
                persona=persona or None,
                display=display,
            )
        except ValidationError as exc:
            raise BusinessError(
                ErrorCode.INTERNAL_ERROR,
                f"Skill 配置格式错误: {skill_id}",
            ) from exc

    def _split_front_matter(self, markdown: str, skill_file: Path) -> tuple[dict[str, Any], str]:
        matcher = self.FRONT_MATTER_PATTERN.match(markdown)
        if matcher is None:
            raise BusinessError(
                ErrorCode.BAD_REQUEST,
                f"Skill 文件格式错误（缺少 front matter）: {skill_file}",
            )

        front_matter = yaml.safe_load(matcher.group(1)) or {}
        if not isinstance(front_matter, dict):
            raise BusinessError(
                ErrorCode.BAD_REQUEST,
                f"Skill front matter 格式错误: {skill_file}",
            )
        body = (matcher.group(2) or "").strip()
        return front_matter, body

    def _load_skill_meta(self, skill_dir: Path) -> dict[str, Any]:
        meta_file = skill_dir / self.SKILL_META_FILE
        if not meta_file.exists():
            return {}
        meta = yaml.safe_load(self._read_text(meta_file)) or {}
        if not isinstance(meta, dict):
            raise BusinessError(
                ErrorCode.INTERNAL_ERROR,
                f"skill meta 格式错误: {meta_file}",
            )
        return meta

    def _parse_display(self, value: Any) -> DisplayDTO | None:
        if not isinstance(value, dict):
            return None
        return DisplayDTO(
            icon=self._string_value(value.get("icon")),
            gradient=self._string_value(value.get("gradient")),
            iconBg=self._string_value(value.get("iconBg")),
            iconColor=self._string_value(value.get("iconColor")),
        )

    def _parse_categories(self, value: Any) -> list[CategoryDTO]:
        if not isinstance(value, list):
            return []

        categories: list[CategoryDTO] = []
        for item in value:
            if not isinstance(item, dict):
                continue
            categories.append(
                CategoryDTO(
                    key=self._string_value(item.get("key")),
                    label=self._string_value(item.get("label")),
                    priority=self._string_value(item.get("priority") or "NORMAL"),
                    ref=item.get("ref"),
                    shared=bool(item.get("shared", False)),
                )
            )
        return categories

    def _read_text(self, path: Path) -> str:
        try:
            return path.read_text(encoding="utf-8")
        except OSError as exc:
            raise BusinessError(
                ErrorCode.INTERNAL_ERROR,
                f"读取 Skill 文件失败: {path}",
            ) from exc

    def _string_value(self, value: Any) -> str:
        return "" if value is None else str(value)

    def _build_reference_section_internal(
        self,
        skill: SkillDTO,
        category_filter: Any,
        max_chars: int,
    ) -> str:
        parts: list[str] = []
        current_length = 0
        for category in skill.categories:
            if not category_filter(category) or not category.ref:
                continue

            effective_skill_id = skill.id
            if skill.id == self.CUSTOM_SKILL_ID and not category.shared:
                mapping = self._category_ref_index.get(category.key)
                if mapping is not None:
                    effective_skill_id = str(mapping["source_skill_id"])

            reference_content = self._load_reference_content(
                effective_skill_id,
                category.ref,
                category.shared,
            )
            if not reference_content:
                continue

            section = f"### {category.label} ({category.key})\n{reference_content}"
            separator_length = 2 if parts else 0
            if current_length + separator_length + len(section) >= max_chars:
                remaining = max_chars - current_length - separator_length
                if remaining > 0:
                    parts.append(section[:remaining] + "\n...（references 已截断）")
                break

            parts.append(section)
            current_length += separator_length + len(section)

        return "\n\n".join(parts) if parts else "未配置 references。"

    def _load_reference_content(
        self,
        skill_id: str,
        reference_file: str,
        shared: bool,
    ) -> str:
        if not self._is_safe_reference_path(reference_file):
            return ""

        for path in self._resolve_reference_paths(skill_id, reference_file, shared):
            content = self._read_reference_content(path)
            if content:
                return content
        return ""

    def _resolve_reference_paths(
        self,
        skill_id: str,
        reference_file: str,
        shared: bool,
    ) -> list[Path]:
        paths: list[Path] = []
        seen: set[Path] = set()

        def add(path: Path) -> None:
            if path not in seen:
                seen.add(path)
                paths.append(path)

        if shared:
            add(self.skills_root / "_shared" / "references" / reference_file)

        if skill_id and skill_id != self.CUSTOM_SKILL_ID:
            add(self.skills_root / skill_id / "references" / reference_file)
            add(self.skills_root / skill_id / reference_file)

        if not shared:
            add(self.skills_root / "_shared" / "references" / reference_file)

        if skill_id == self.CUSTOM_SKILL_ID or shared:
            for preset_skill_id in sorted(self._skills):
                add(self.skills_root / preset_skill_id / "references" / reference_file)
                add(self.skills_root / preset_skill_id / reference_file)

        return paths

    def _read_reference_content(self, path: Path) -> str:
        if path in self._reference_cache:
            return self._reference_cache[path]
        if not path.exists() or not path.is_file():
            self._reference_cache[path] = ""
            return ""
        try:
            content = path.read_text(encoding="utf-8").strip()
        except OSError:
            content = ""
        if len(content) > self.MAX_SINGLE_REFERENCE_CHARS:
            content = content[: self.MAX_SINGLE_REFERENCE_CHARS] + "\n...（单文件内容已截断）"
        self._reference_cache[path] = content
        return content

    def _is_safe_reference_path(self, reference_file: str) -> bool:
        return (
            ".." not in reference_file
            and not reference_file.startswith("/")
            and not reference_file.startswith("\\")
            and bool(self.SAFE_REFERENCE_PATTERN.match(reference_file))
        )

    def _sanitize_category_key(self, key: str) -> str:
        trimmed = key.strip()
        if not trimmed:
            return "UNKNOWN"
        if len(trimmed) > self.MAX_CATEGORY_KEY_LENGTH:
            trimmed = trimmed[: self.MAX_CATEGORY_KEY_LENGTH]
        upper = re.sub(r"[^A-Z0-9_]", "_", trimmed.upper())
        if not upper:
            return "UNKNOWN"
        if not upper[0].isalpha():
            upper = "CAT_" + upper
        return upper

    def _sanitize_category_label(self, label: str) -> str:
        trimmed = re.sub(r"[\r\n]+", " ", label.strip())
        if not trimmed:
            return "未命名"
        if len(trimmed) > self.MAX_CATEGORY_LABEL_LENGTH:
            return trimmed[: self.MAX_CATEGORY_LABEL_LENGTH]
        return trimmed
