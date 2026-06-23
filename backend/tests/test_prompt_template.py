from app.services.prompt_template_service import PromptTemplateService


def test_render_jd_parse_prompt_injects_reference_file_list() -> None:
    service = PromptTemplateService()

    prompt = service.render(
        "jd-parse-system.st",
        {
            "referenceFileList": "| 文件名 | 范围 | 来源 Skill | 覆盖内容 |\n",
        },
    )

    assert "你是一位资深的面试官和招聘专家" in prompt
    assert "| 文件名 | 范围 | 来源 Skill | 覆盖内容 |" in prompt
    assert "{referenceFileList}" not in prompt
