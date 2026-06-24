# oh-my-interview FastAPI/LangGraph 迁移设计

## 当前状态说明

本文档记录的是首轮 FastAPI/LangGraph 迁移设计和最小可运行切片边界。当前最新执行状态以 `docs/python-migration-execution-plan.md` 和父目录 `../HANDOFF.md` 为准。

截至当前：

- FastAPI 后端骨架、统一 `Result`、全局异常、健康检查已完成。
- `/api/interview/skills` 列表和详情已完成。
- `/api/interview/skills/parse-jd` 已从首轮占位推进到真实调用链：Prompt 模板、PromptSanitizer、结构化输出、OpenAI-compatible client、本地 reference 纠偏均已接入；真实 API Key 环境验收仍待补。
- `/api/llm-provider` 基础读取、DB-backed read/write、密钥加密、默认切换、已保存 Provider 测试、未保存表单临时测试和候选 URL fallback 已完成；语音写入/测试和真实 PostgreSQL 环境验收仍待继续。
- `/api/knowledgebase` query 基础闭环切片已完成：list/detail/category/search/stats/delete 走 SQLAlchemy repository；multipart upload、本地文件存储、SHA-256 去重、TXT/MD/PDF/DOCX 解析、原文件 download、OpenAI-compatible embeddings、`vector_store`、同步 `revectorize`、非流式 `query` 和基础 `query/stream` 已接通；更细的 SSE 事件协议和 RAG graph 仍待继续。
- `/api/rag-chat`、`/api/resumes`、`/api/interview/sessions`、`/api/interview-schedule` 和 `/api/voice-interview` 已完成基础切片：RAG Chat 支持会话和流式消息，Resume 支持上传/分析/CRUD，文字 Interview 支持会话、当前题、暂存/提交答案、完成、同步基础报告、历史详情和 PDF 占位导出；Interview Schedule 支持规则解析、日程 CRUD、状态流转和过期 PENDING 取消；Voice Interview 支持 HTTP 会话管理、占位 WebSocket、消息持久化和同步基础评估。
- Java 后端退场已进入准备阶段，当前只完成切换说明和准入条件梳理；`app/` 在资源解耦、真实语音链路、worker、部署和前端验收完成前继续保留。
- LangChain/LangGraph 仍按需后置，预计从 RAG、Resume、Interview 这类多步骤流程开始引入。

## 目标和边界

本轮只启动 Python 化迁移的第一个可运行切片：在 `oh-my-interview/backend/` 新增独立 FastAPI 后端，保留 `frontend/` 和现有 Java `app/`。`app/` 继续作为资源和行为参考，暂不删除、不移动、不批量翻译 Java 文件。

首轮交付范围：

- 建立 Python 3.12 + uv 后端骨架。
- 兼容前端统一响应契约。
- 增加全局异常处理，确保普通 API 失败返回 HTTP 200 + `Result`。
- 实现 `GET /api/health`。
- 实现首个 `skill` API 切片：列表、详情、`parse-jd` 占位。

暂缓范围：

- Redis Stream、RustFS/S3 真实后端。
- RAG 查询回答、SSE 事件协议和 LangGraph 真实 graph 实现。
- 简历分析、文字面试、Interview Schedule AI 邀请解析、语音面试真实 ASR/TTS/LLM 工作流；当前 Resume/文字 Interview/Interview Schedule/Voice Interview 仅完成同步基础闭环，真实 graph/worker/音频链路后置。
- LangChain/LangGraph 依赖引入。
- 前端 API 文件修改。

## 现有契约来源

前端统一响应契约来自 `frontend/src/api/request.ts`：

- `frontend/src/api/request.ts:12` 到 `request.ts:15` 定义 `Result<T>` 字段为 `code`、`message`、`data`。
- `frontend/src/api/request.ts:109` 到 `request.ts:129` 约定后端普通响应为 HTTP 200 + `Result`；`code === 200` 时返回 `data`，否则抛出 `message`。

Java 响应封装来自 `app/src/main/java/interview/guide/common/result/Result.java`：

- `Result.java:13` 到 `Result.java:15` 固定字段为 `code`、`message`、`data`。
- `Result.java:25` 到 `Result.java:44` 固定成功码 `200`、默认成功消息 `success`，失败响应 `data = null`。

Java 全局异常行为来自 `app/src/main/java/interview/guide/common/exception/GlobalExceptionHandler.java`：

- `GlobalExceptionHandler.java:31` 到 `GlobalExceptionHandler.java:35` 业务异常返回 HTTP 200 + `Result.error(code, message)`。
- `GlobalExceptionHandler.java:133` 到 `GlobalExceptionHandler.java:148` 将 404 和 405 也转换为 HTTP 200 + `Result`。

Skill 前端契约来自 `frontend/src/api/skill.ts`：

- `skill.ts:3` 到 `skill.ts:9` 定义 `CategoryDTO`。
- `skill.ts:11` 到 `skill.ts:16` 定义 `DisplayDTO`。
- `skill.ts:18` 到 `skill.ts:26` 定义 `SkillDTO`。
- `skill.ts:29` 到 `skill.ts:40` 调用 `/api/interview/skills`、`/api/interview/skills/{id}`、`/api/interview/skills/parse-jd`。

Skill Java 参考来自 `app/src/main/java/interview/guide/modules/interview/skill/`：

- `InterviewSkillController.java:26` 到 `InterviewSkillController.java:39` 是首轮要复刻的三个路由。
- `InterviewSkillService.java:92` 到 `InterviewSkillService.java:117` 从 `classpath:skills/*/SKILL.md` 加载预设 skill，并排除 `_shared`。
- `InterviewSkillService.java:410` 到 `InterviewSkillService.java:439` 从 `SKILL.md` front matter、正文 persona 和 `skill.meta.yml` 聚合运行时配置。
- `InterviewSkillService.java:595` 到 `InterviewSkillService.java:631` 定义返回给前端的 `SkillDTO` 字段。

## Java Controller 到 FastAPI Router 迁移规则

迁移时按前端 API 文件和 Java Controller 双向校验，不重新设计路径。

| Java 形态 | FastAPI 形态 | 规则 |
| --- | --- | --- |
| `@RestController` | `app/api/*.py` 中的 `APIRouter` | 每个业务模块一个或多个 router，Controller 只做路由、校验、委托 |
| `@RequestMapping("/api/...")` | `app.include_router(router, prefix="/api")` + router 自身 prefix | 保持前端 URL 不变 |
| `@GetMapping` / `@PostMapping` | `@router.get` / `@router.post` | HTTP 方法和路径必须兼容前端 |
| `record XxxRequest` | `app/schemas/*.py` Pydantic `BaseModel` | 字段名保持前端大小写，如 `jdText`、`sourceJd` |
| `Result<T>` | `app/core/response.py` 的 `Result[T]` | 普通业务 API 不直接返回裸对象 |
| `BusinessException` | `app/core/errors.py` 的 `BusinessError` | 业务失败不抛 HTTP 异常给前端 |
| `GlobalExceptionHandler` | FastAPI exception handler | 业务错误、校验、404、405、未知异常统一转 `Result` |

不迁移 Java 注解语义本身。限流、事务、异步、Repository、MapStruct 等能力要用 Python 生态重建，而不是按注解逐个翻译。

## Result 兼容方案

Python 版 `backend/app/core/response.py` 固定：

```python
{
  "code": number,
  "message": string,
  "data": any | null
}
```

约定：

- `success(data=None, message="success")` 返回 `code=200`。
- `error(code, message)` 返回 `data=None`。
- 普通业务失败返回 HTTP 200，错误码放在 `code`。
- FastAPI validation、404、405、未捕获异常都由 `backend/app/core/errors.py` 转成 `Result`。
- SSE、WebSocket 和文件下载是后续阶段的例外，需要分别对齐 `frontend/src/api/stream.ts` 和下载逻辑，不强行套普通 JSON 响应。

首轮错误码在 Python 中先覆盖当前切片需要的值：

- `400 BAD_REQUEST`
- `404 NOT_FOUND`
- `405 METHOD_NOT_ALLOWED`
- `500 INTERNAL_ERROR`
- `7001 AI_SERVICE_UNAVAILABLE`

后续迁移具体模块时，再按 `app/src/main/java/interview/guide/common/exception/ErrorCode.java` 补齐对应错误码。

## Skill 首个切片

FastAPI 首轮实现：

- `GET /api/interview/skills`
- `GET /api/interview/skills/{id}`
- `POST /api/interview/skills/parse-jd`

数据源继续读取现有 Java 资源目录：

- `app/src/main/resources/skills/*/SKILL.md`
- `app/src/main/resources/skills/*/skill.meta.yml`

读取规则：

- 排除 `app/src/main/resources/skills/_shared`，它只作为 reference 资源目录。
- `SKILL.md` front matter 读取 `name`、`description`。
- `SKILL.md` front matter 之后的正文作为 `persona`。
- `skill.meta.yml` 读取 `displayName`、`display`、`categories`。
- `SkillDTO.name` 优先使用 `displayName`，否则使用 front matter 的 `name`。
- `SkillDTO.isPreset = true`。
- `SkillDTO.sourceJd = null`。
- `CategoryDTO` 字段保持 `key`、`label`、`priority`、`ref`、`shared`。

`parse-jd` 首轮边界曾只保留接口契约：

- `jdText` 为空或短文本时返回 `code=400`。
- 长文本返回 `code=7001` 和明确的阶段性未实现消息。
- 等 `llm-provider`、PromptSanitizer、结构化输出和 LangGraph 边界迁移后，再实现真实 JD 解析。

当前实现状态：

- 短文本仍返回 `code=400`。
- 长文本已接入 Prompt 模板、PromptSanitizer、结构化输出和 OpenAI-compatible client。
- 缺少 API Key 时返回 `code=7001` 和明确未配置 apiKey 消息。
- LLM 返回的 category 会按本地 category reference 索引修正 `ref/shared`；未知 category 会清洗 key/label 并丢弃不安全 reference。
- 真实 API Key 环境下的模型输出质量仍待手工验收。

## 后续 RAG 和 LangGraph 边界

LangGraph 目录先落位在 `backend/app/ai/graphs/`，首轮不引入真实依赖。原因是当前 `skill` 切片不需要 graph，过早引入会扩大安装、测试和运行面。

后续建议按模块引入：

- `rag_chat_graph`：查询改写、检索、回答生成、SSE 错误降级。
- `resume_analysis_graph`：文件解析、简历结构化提取、评估报告生成。
- `interview_session_graph`：题目生成、回答接收、追问和阶段推进。
- `answer_evaluation_graph`：评分、反馈、报告片段聚合。

每个 graph 迁移前都要先确认前端 API 和 Java Controller 的字段契约，再补单元测试和接口测试。

## 语音面试迁移边界

语音面试涉及 WebSocket、音频二进制协议、ASR/TTS、暂停恢复、评估轮询和会话状态。当前已完成 HTTP 会话管理、基础 WebSocket 连接、文本 submit、占位追问、消息持久化和同步基础评估；真实音频协议、ASR/TTS 和 LLM 追问仍未完成。

继续迁移前置条件：

- HTTP API 的 `Result` 行为和基础 WebSocket 连接保持稳定。
- 前端 WebSocket 消息协议继续从 `frontend/src/api/voiceInterview.ts` 和相关页面整理成测试用例。
- 真实 ASR/TTS 接入前先明确二进制音频包、字幕事件、`audio_chunk`、`audio_complete`、错误事件和断线恢复语义。
- Redis worker/Stream 或等价后台任务接入前，继续保留同步基础评估兜底，避免前端无限轮询。

## 验证命令

后端：

```bash
cd /home/xuwenzheng/2_github/Agent开发/interview/oh-my-interview/backend
uv sync --python 3.12
.venv/bin/python -m pytest
.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8080
```

前端：

```bash
cd /home/xuwenzheng/2_github/Agent开发/interview/oh-my-interview/frontend
pnpm run build
```

手工验收接口：

```bash
curl http://localhost:8080/api/health
curl http://localhost:8080/api/interview/skills
curl http://localhost:8080/api/interview/skills/python-backend
curl -X POST http://localhost:8080/api/interview/skills/parse-jd \
  -H 'Content-Type: application/json' \
  -d '{"jdText":"Python 后端工程师，负责 FastAPI 服务、数据库设计、缓存治理、部署运维和线上故障排查，需要有完整项目经验。"}'
```
