# oh-my-interview 迁移执行计划

## 迁移总目标

在 `/home/xuwenzheng/2_github/Agent开发/interview/oh-my-interview` 中，用 Python/FastAPI/LangChain/LangGraph 逐步替换 Java/Spring Boot/Spring AI 后端，同时保留现有 React 前端和 API 契约。迁移过程按可运行切片推进，每个切片都必须满足：

- 前端 `frontend/src/api/*.ts` 路径、字段和 `Result` 响应兼容。
- 普通 HTTP API 仍返回 HTTP 200 + `{ code, message, data }`。
- 每个模块先写 pytest，再实现。
- Java `app/` 在完全替换前保留为行为和资源参考。
- 不在远端策略确认前 push。

## 迁移原则

- 目标没有变化：当前任务只做原项目 Python 化重构，不扩展到面试内容优化、简历包装或新产品功能。
- 语义一致优先：Java 原项目中的工程化和生产级细节要尽量保留，允许改成 Python 生态实现，但不轻易重写业务语义。
- 前端兼容优先：React/TypeScript 前端暂不迁移，Python 后端必须兼容现有 `frontend/src/api/*.ts`。
- 共享基础设施优先：数据库、事务、Provider 配置、密钥加密、文件存储、Redis/worker 等基础能力先稳定，再迁移依赖它们的 RAG、Resume、Interview。
- LangChain/LangGraph 按需引入：当前 Skill/JD 切片用 plain OpenAI-compatible client 和结构化 wrapper 即可；RAG、Resume、Interview 这类多步骤流程开始迁移时再引入 graph。
- Java 资源过渡复用：当前 Python 仍读取 `app/src/main/resources`，这是为了快速保持语义一致；数据库和资源层迁移后再逐步解耦。

## 总体状态

| 阶段 | 模块 | 状态 | 当前说明 |
| --- | --- | --- | --- |
| 0 | 仓库边界和首轮提交 | 已完成 | 首轮 FastAPI 基础切片已提交，commit `bda23c2` |
| 1 | 后端基础骨架 | 已完成 | `backend/`、Python 3.12、uv、FastAPI app、pytest 已落地 |
| 2 | 统一响应和异常 | 已完成 | `Result`、业务异常、validation、404、405、500 均已包装 |
| 3 | Skill 基础 API | 已完成基础切片 | 列表、详情、`parse-jd` 基础调用链已完成 |
| 4 | LLM Provider 基础 API | 已完成基础切片 | 配置读取、DB-backed read/write、已保存/临时 Provider 连通性测试和候选 URL fallback 已完成，语音真实测试后置 |
| 5 | Skill 深层能力 | 已完成基础切片 | reference 注入、题量分配、自定义 Skill、评估参考基线已迁移 |
| 6 | 真实 JD 解析 | 已完成基础调用链 | PromptSanitizer、Prompt 模板、结构化输出 invoker、OpenAI-compatible client、`SkillService.parse_jd` 调用路径和本地 reference 纠偏已迁移；真实 API Key 环境验收待补 |
| 7 | 数据库基础层 | 已完成基础切片 | SQLAlchemy 2.x、Alembic、psycopg、session scope、Provider/GlobalSetting model、repository、API Key 加密、bootstrap seed、DB-backed Provider read/write 和 router/startup 开关接入已落地；真实 PostgreSQL 手工验收待补 |
| 8 | 文件存储和解析 | 已完成基础切片 | 本地文件存储、SHA-256 去重、文件校验、TXT/MD/PDF/DOCX 解析已落地；RustFS/S3 真实后端和旧 `.doc` 解析策略待继续 |
| 9 | KnowledgeBase/RAG | 已完成 query 基础闭环切片 + query 完善 | `knowledge_bases` 和 `vector_store` model/repository、multipart upload、原文件 download、OpenAI-compatible embedding client、同步 `revectorize`、非流式 `/api/knowledgebase/query`、query rewrite、history 格式化、SSE `[DONE]` 标记和错误降级已落地；真实 pgvector 验收和 RAG graph 待继续 |
| 10 | RAG Chat | 已完成基础切片 | session/message model、CRUD、流式消息（SSE event 模式）、历史上下文加载已落地；真实环境验收待补 |
| 11 | Resume | 已完成基础切片 | upload（SHA-256 去重 + 文件校验 + 文本解析 + 本地存储）、同步 LLM 结构化分析（5 维度评分）、list/detail/delete/reanalyze 已落地；PDF 导出和异步分析待继续 |
| 12 | 文字 Interview | 已完成基础切片 | session/answer model、CRUD、当前题、暂存/提交答案、提前交卷、同步基础报告、历史详情和 PDF 占位导出已落地；真实 LLM 出题 graph、回答评估 graph、异步评估和正式 PDF 待继续 |
| 13 | Interview Schedule | 已完成基础切片 | `interview_schedule` model/repository、规则邀请解析、CRUD、状态流转和过期 PENDING 取消已落地；AI 邀请解析待继续 |
| 14 | Voice Interview | 已完成基础切片 | `voice_interview_sessions/messages/evaluations` model/repository、HTTP 会话管理、占位 WebSocket、消息持久化和同步基础评估已落地；真实 ASR/TTS/LLM 追问待继续 |
| 15 | Java 后端退场 | 退场准备中 | 已完成退场前置检查和本地切换说明；Java `app/` 仍保留为行为/资源/部署参考，真实 ASR/TTS、worker、生产部署和前端手工验收完成前不删除 |

## Java 到 Python 技术映射

| Java/Spring 技术 | Python 目标方案 | 迁移优先级 | 状态 |
| --- | --- | --- | --- |
| Spring Boot WebMVC | FastAPI + APIRouter | P0 | 已开始 |
| Gradle/Java 21 | uv/Python 3.12 | P0 | 已完成基础 |
| `Result<T>` | Pydantic `Result[T]` | P0 | 已完成 |
| `GlobalExceptionHandler` | FastAPI exception handlers | P0 | 已完成基础 |
| Jakarta Validation | Pydantic schema validators | P0 | 已开始 |
| SpringDoc OpenAPI | FastAPI OpenAPI | P1 | 基础可用，未定制 |
| Spring AI ChatClient | OpenAI-compatible client + LangChain/LangGraph | P0 | 已完成 OpenAI-compatible chat 基础客户端；LangChain/LangGraph 待流程型模块引入 |
| BeanOutputConverter/StructuredOutputInvoker | Pydantic schema + structured output wrapper | P0 | 已完成基础 wrapper |
| Spring Data JPA | SQLAlchemy 2.x Repository | P0 | 已完成 Provider/GlobalSetting/KnowledgeBase 基础 model 和 repository |
| `@Transactional` | SQLAlchemy session boundary | P0 | 已完成同步 session scope 基础，Provider 和 KnowledgeBase 基础 service 已接入 |
| PostgreSQL | psycopg/asyncpg + SQLAlchemy | P0 | 已完成 psycopg + SQLAlchemy + Alembic 基础配置 |
| pgvector | pgvector Python integration | P0 | 已完成 `vector_store` model、Alembic 迁移、pgvector cosine 检索 repository 基础；真实 PostgreSQL 手工验收待补 |
| Redisson/Redis Stream | redis-py asyncio + worker | P1 | 待开始 |
| AWS S3 SDK/RustFS | boto3/aioboto3 | P1 | 已完成本地存储适配，RustFS/S3 真实后端待继续 |
| Apache Tika | pypdf/python-docx/unstructured/tika | P1 | 已完成 pypdf 和 python-docx 基础解析；旧 `.doc` 解析策略待继续 |
| MapStruct | Pydantic model + mapper function | P1 | 已在 Skill 中部分使用 |
| iText PDF | WeasyPrint/ReportLab/pypdf | P2 | 待开始 |
| WebSocket | FastAPI WebSocket | P2 | 已完成 Voice Interview 基础连接；真实音频协议待继续 |
| Micrometer/Actuator | health route + prometheus-client | P2 | health 已完成，metrics 待开始 |
| `@RateLimit` | Redis middleware/dependency | P2 | 待开始 |

## API 迁移顺序

| 顺序 | 前端契约 | Python 目标 | 验收重点 |
| --- | --- | --- | --- |
| 1 | `frontend/src/api/skill.ts` | `/api/interview/skills/**` | 已完成基础切片 |
| 2 | `frontend/src/api/llmProvider.ts` | `/api/llm-provider/**` | Settings 页基础读写、默认切换、删除保护、已保存/临时 Provider 测试已完成基础兼容 |
| 3 | `frontend/src/api/stream.ts` | SSE 基础兼容 | JSON 错误和真正 SSE 分开处理 |
| 4 | `frontend/src/api/knowledgebase.ts` | `/api/knowledgebase/**` | list/detail/category/search/stats/delete、multipart upload、原文件 download、revectorize、非流式 query、`query/stream` 已完成基础兼容；SSE 事件协议仍待继续 |
| 5 | `frontend/src/api/ragChat.ts` | `/api/rag-chat/**` | 会话、消息、流式回答 |
| 6 | `frontend/src/api/resume.ts` | `/api/resumes/**` | 上传、分析、报告 |
| 7 | `frontend/src/api/interview.ts` | `/api/interview/**` | 创建会话、问题、答案、完成、报告已完成基础兼容；真实评估 graph 待继续 |
| 8 | `frontend/src/api/interviewSchedule.ts` | `/api/interview-schedule/**` | parse、create、get、list、update、delete、status 已完成基础兼容；AI 邀请解析待继续 |
| 9 | `frontend/src/api/voiceInterview.ts` | `/api/voice-interview/**` + WebSocket | create/get/list/end/pause/resume/messages/evaluation 和基础 WebSocket 已完成兼容；真实 ASR/TTS/音频协议待继续 |

## 已完成切片：LLM Provider 基础 API

### 目标

已迁移配置读取、DB-backed 写入和前端 Settings 页需要的基础接口：

- `GET /api/llm-provider/list`
- `GET /api/llm-provider/{id}`
- `GET /api/llm-provider/default-provider`
- `PUT /api/llm-provider/default-provider`
- `PUT /api/llm-provider/default-embedding-provider`
- `POST /api/llm-provider`
- `PUT /api/llm-provider/{id}`
- `DELETE /api/llm-provider/{id}`
- `POST /api/llm-provider/{id}/test`
- `POST /api/llm-provider/test`
- `GET /api/llm-provider/voice/asr`
- `GET /api/llm-provider/voice/tts`
- `POST /api/llm-provider/reload`

本切片仍暂缓语音写入和语音连通性：

- `PUT /api/llm-provider/voice/asr`
- `PUT /api/llm-provider/voice/tts`
- `POST /api/llm-provider/voice/asr/test`

### 数据来源

首轮读取现有 Java 配置：

- `app/src/main/resources/application.yml` 的 `app.ai.default-provider`
- `app/src/main/resources/application.yml` 的 `app.ai.default-embedding-provider`
- `app/src/main/resources/application.yml` 的 `app.ai.embedding-dimensions`
- `app/src/main/resources/application.yml` 的 `app.ai.providers`
- ASR/TTS 默认值读取同一配置树中已有 voice 配置；缺失时返回 Python 侧默认值。

环境变量占位符按 `${ENV:default}` 解析：

- 环境变量存在时用环境变量。
- 有默认值时用默认值。
- 没有默认值时按空字符串处理。

### 暂缓原因

Provider 写入、删除、默认切换已优先走 DB-backed 分支，legacy YAML 写回仍保持明确暂缓错误。ASR/TTS 测试还涉及语音 SDK 或 WebSocket 连通性，继续后置，避免语音协议风险过早扩散。

### 验收结果

- 当前后端全量 `.venv/bin/python -m pytest` 通过：154 passed。
- `GET /api/llm-provider/list` 返回 `dashscope`、`lmstudio`、`kimi`、`deepseek`、`glm`。
- `GET /api/llm-provider/default-provider` 返回 `dashscope`。
- `GET /api/llm-provider/voice/asr` 和 `GET /api/llm-provider/voice/tts` 返回现有 Java 配置中的 Qwen ASR/TTS 默认值。
- `POST /api/llm-provider/{id}/test` 返回 `ProviderTestResult`。当前无 API Key 时为 `code=200`、`success=false`、消息包含 `apiKey`；可用 API Key 环境下按 Java 候选 URL 规则调用 OpenAI-compatible `/chat/completions`。
- `POST /api/llm-provider/test` 支持 Settings 弹窗中的未保存表单配置测试；编辑已保存 Provider 且 API Key 留空时沿用已保存密钥。

## 后续执行计划

### A. 数据库基础层

当前状态：已完成基础切片。该阶段已经为 Provider 写入、KnowledgeBase、Resume 和 Interview 的持久化迁移建立最小基础；Provider service 和 router 已支持 DB-backed read/write，默认开关关闭时仍走 YAML legacy。

已完成：

1. 引入 SQLAlchemy 2.x、Alembic、PostgreSQL 驱动和配置。
2. 建立 app 生命周期内的 engine dispose、SessionLocal、`session_scope` 和 `get_db`。
3. 迁移 Java Provider 相关 Entity 和 GlobalSetting 的 Python model。
4. 建立 Provider/GlobalSetting repository 层。
5. 建立 SQLite 内存测试策略，覆盖 metadata 建表、repository 查询、singleton 读取、session 提交/回滚。
6. 新增首个 Alembic 建表迁移：`llm_provider_config`、`llm_global_setting`。
7. 迁移 Java `ApiKeyEncryptionService` 基础语义：AES-GCM、12 字节 nonce、base64、32 字节 base64 key 优先、SHA-256 fallback、显式开发 fallback。
8. 迁移 Java `LlmProviderBootstrapService` 基础语义：Provider 表为空才 seed，GlobalSetting 单独 ensure，内置 Provider 从 `application.yml` 读取并加密保存。
9. 增加 `LlmProviderService` DB-backed read 分支：list/detail/default-provider/runtime config 优先读 repository，runtime config 走 `ApiKeyEncryptionService.decrypt()`。
10. 增加 DB-aware router dependency 和 startup bootstrap helper；默认 `llm_provider_db_enabled=false`，避免无 PostgreSQL 或无加密 key 的本地环境被强制打断。
11. 增加 DB-backed write 分支：create/update/delete/default-provider/default-embedding-provider 写入 repository，legacy 模式仍返回明确暂缓错误。

验收结果：

- `.venv/bin/python -m pytest` 通过：154 passed，仍有 1 个 Starlette TestClient deprecation warning 和既有 `tests/test_resume.py` deprecation warnings。
- `uv run alembic -c alembic.ini upgrade head --sql` 可离线渲染 PostgreSQL DDL。
- 已修正 `llm_global_setting.id` 的 Alembic 自增偏差，保持 Java singleton 无 `@GeneratedValue` 语义。

待完成：

1. 补充真实 PostgreSQL 环境手工验收：设置 `INTERVIEW_LLM_PROVIDER_DB_ENABLED=true` 和 `APP_AI_CONFIG_ENCRYPTION_KEY`，运行 Alembic 和后端启动，确认 bootstrap seed 成功。
2. 验收 DB-backed Provider 写接口：create/update/delete/default-provider/default-embedding-provider。
3. 根据手工验收结果决定是否默认启用 DB-backed Provider，或继续保持显式开关。

### B. LLM Provider 完整化

当前状态：基础读取、已保存 Provider 连通性测试、未保存表单临时测试、候选 URL fallback、数据库基础层、密钥加密、seed 策略、DB-backed read/write 和 router/startup 开关接入已完成基础切片；真实 PostgreSQL 和真实 API Key 手工验收仍待继续。

已完成：

1. 增强 Provider `test` 接口：支持前端未保存配置的临时测试。
2. 支持候选 URL fallback，复刻 Java `buildConnectivityTestUrls()` 行为。
3. 补齐连通性失败目标 URL、HTTP 状态和响应体缩略。
4. Settings 页新增弹窗内“测试连接”按钮，并保留卡片上的已保存 Provider 测试按钮。

待完成：

1. 补充真实 PostgreSQL 下 DB-backed Provider CRUD 手工验收。
2. 在真实 API Key 环境下验收已保存 Provider 测试和未保存表单测试。
3. 根据实际验收决定 legacy YAML 写回策略是否还需要迁移。

### C. Skill 深层能力

当前状态：已完成基础切片。

1. 迁移 reference 文件安全读取。
2. 迁移 `buildCustomSkill`。
3. 迁移 category 到 reference 的索引构建。
4. 迁移题目分配 `calculateAllocation`。
5. 迁移评估参考基线 `buildEvaluationReferenceSection`。

验收结果：

- 当前后端全量 `.venv/bin/python -m pytest` 通过：154 passed。
- 已覆盖 `calculate_allocation`、`build_allocation_description`、`build_reference_section`、`build_evaluation_reference_section`、`build_custom_skill`。
- custom skill 可按本地 category reference 索引纠正 LLM/JD 解析返回的 `ref/shared`。
- reference 读取保留 Java 行为：优先 shared 资源，再查 skill-local 资源，custom 模式下可回源原始 skill。

### D. 真实 JD 解析

当前状态：基础调用链已完成，真实 API Key 环境验收待补。

1. 迁移 Prompt 模板加载。
2. 迁移 PromptSanitizer。
3. 建立 Python 结构化输出 invoker。
4. 使用 LLM Provider 的 plain client 做 JD 解析。
5. 将结果按本地 categoryRefIndex 纠正 ref/shared。

已完成：

- `PromptSanitizer` 迁移 Java 的角色标记、注入短语、静态分隔符和 data-boundary 标签过滤。
- `PromptTemplateService` 可读取并渲染 `app/src/main/resources/prompts/jd-parse-system.st`。
- `StructuredOutputInvoker` 支持追加安全边界、JSON fence 提取、Pydantic schema 校验和失败重试。
- `OpenAICompatibleChatClient` 支持 baseUrl 版本补全、`/chat/completions` 调用、超时、HTTP 状态错误、非 JSON 响应、空响应和格式错误转换。
- `LlmProviderService.get_runtime_config` 可从现有 `application.yml` 解析默认 Provider，缺少 API Key 时返回 `7001` 明确错误。
- `SkillService.parse_jd` 已从暂缓错误切换为 Prompt 模板 + sanitizer + structured output + OpenAI-compatible client 调用路径。
- `parse-jd` 已复用本地 categoryRefIndex 纠正已知 category 的 `ref/shared`，未知 category 会清洗 key/label 并丢弃不安全 reference。
- `.venv/bin/python -m pytest` 通过：154 passed。
- `pnpm run build` 通过；仍有既有 Browserslist、CSS `:where()` minify 和大 chunk warning。

待完成：

- 在可用 API Key 环境下手工验收 `POST /api/interview/skills/parse-jd` 的真实模型返回。
- 在真实 API Key 环境下手工验收 Provider 已保存配置测试和未保存表单配置测试。
- 后续根据实际模型输出质量再决定是否引入 LangChain/LangGraph structured output。

### E. 异步层和任务状态

1. 引入 Redis Stream 或等价 redis-py asyncio worker。
2. 建立后台任务状态、重试、幂等处理约束。
3. 对齐 Java 异步任务恢复、pending 恢复和失败记录语义。

### F. RAG/KnowledgeBase

当前状态：已完成 query 基础闭环切片，本地文件存储、文档解析、元数据读写、`vector_store`、embedding 调用、同步 `revectorize`、非流式 query 和基础 `query/stream` SSE 已经接通；更细的流式事件协议和 graph 待继续。

已完成：

1. 新增 `knowledge_bases` SQLAlchemy model，对齐 Java `KnowledgeBaseEntity` 字段和 `idx_kb_hash`、`idx_kb_category` 索引。
2. 新增 Alembic 迁移 `20260623_0002_create_knowledge_base_tables.py`。
3. 新增 KnowledgeBase repository，支持 list、状态过滤、time/size/access/question 排序、分类、未分类、关键词搜索、统计和删除。
4. 新增 KnowledgeBase service/router，兼容前端 `/api/knowledgebase/**` 的基础路径。
5. 新增 `LocalFileStorageService`、`FileHashService`、`FileValidationService`、`ContentTypeDetectionService` 和 `DocumentParseService`，支持本地文件保存、SHA-256 去重、50MB 大小限制、类型校验和文本清洗。
6. `POST /api/knowledgebase/upload` 已接入 multipart 文件上传，成功后写入 `knowledge_bases` 元数据并返回 `vectorStatus=PENDING`；重复文件按 hash 命中已有记录并增加访问次数。
7. `GET /api/knowledgebase/{id}/download` 已返回原文件 bytes、content type 和 `Content-Disposition`。
8. TXT/MD/PDF/DOCX 文本提取已接入；旧 `.doc` 目前返回明确解析错误，建议先转换为 DOCX、PDF、TXT 或 MD。
9. 新增 `vector_store` SQLAlchemy model 和 Alembic 迁移 `20260623_0003_create_vector_store_table.py`，离线 SQL 会创建 `vector` 扩展、`embedding VECTOR(1024)` 和 metadata 表达式索引。
10. 新增 OpenAI-compatible `/embeddings` client，复用 baseUrl `/v1` 补全逻辑，按默认 embedding provider 读取 `embeddingModel`、`embeddingDimensions` 和 API Key。
11. 新增 KnowledgeBase vector repository/service：文本切分、最多 10 条一批 embedding、pending metadata、成功 promote、失败清理 pending，SQLite 测试回退 Python cosine，PostgreSQL 路径使用 pgvector cosine distance。
12. `POST /api/knowledgebase/{id}/revectorize` 已从占位改成同步基础路径：下载原文件、重新解析、向量化、更新 `PROCESSING/COMPLETED/FAILED` 和 `chunk_count`。真实环境仍依赖可用默认 embedding provider 和 PostgreSQL pgvector。
13. 新增 `KnowledgeBaseQueryService`：按 `app.ai.rag.search` 的 short/medium/long 参数选择 topK 和 minScore，按 `knowledgeBaseIds` 过滤，更新 `questionCount`，再用 query prompt 和默认 chat provider 生成非流式回答。
14. `POST /api/knowledgebase/query` 已返回真实 `QueryResponse`；`POST /api/knowledgebase/query/stream` 已返回基础 SSE 流式回答，后续可继续补事件协议、心跳和错误降级。
15. `.venv/bin/python -m pytest` 通过：154 passed；`.venv/bin/python -m alembic -c alembic.ini upgrade head --sql` 可渲染 Provider、KnowledgeBase、VectorStore、RagChat、Resume、Interview、InterviewSchedule、VoiceInterview 八个迁移；`pnpm run build` 之前通过。

待完成：

1. 根据部署目标决定是否把当前本地存储替换或扩展为 RustFS/S3 兼容后端。
2. 明确旧 `.doc` 解析策略：继续返回可操作错误，或引入 tika/unstructured/libreoffice 转换链。
3. 真实 PostgreSQL + pgvector + 默认 embedding/chat provider 手工验收 `revectorize` 和 `query`。
4. 根据 Java `KnowledgeBaseQueryService` 补 query rewrite、history 和 no-result 细节。
5. `query/stream` 的事件协议、心跳和错误降级。
6. Redis/worker 异步向量化任务状态。
7. `rag_chat_graph`。

### G. Resume 和文字面试

当前状态：Resume 和文字 Interview 均已完成基础切片。Resume 已支持上传、解析、同步 LLM 结构化分析、list/detail/delete/reanalyze；文字 Interview 已支持前端契约需要的会话创建、未完成会话复用、Skill 分类兜底出题、当前题、暂存答案、提交答案、提前交卷、同步基础报告、历史详情、删除和 PDF 占位导出。

已完成：

1. Resume 上传和解析（PDF/DOCX/TXT/MD 基础解析复用文件服务）。
2. Resume 同步 LLM 结构化分析（5 维度评分）。
3. `interview_sessions` / `interview_answers` SQLAlchemy model 和 Alembic 迁移。
4. `/api/interview/sessions/**` 基础路由闭环，对齐 `frontend/src/api/interview.ts` 和 `frontend/src/api/history.ts`。
5. 文字面试基础报告生成和历史详情返回。

待完成：

1. `resume_analysis_graph`：把当前同步分析升级为可恢复、可观测的 graph/worker 流程。
2. `interview_session_graph`：接入真实 LLM 出题、追问和历史去重。
3. `answer_evaluation_graph`：接入真实结构化评分、参考答案和报告聚合。
4. 正式 PDF 导出（当前文字 Interview 仅提供 `application/pdf` 占位 bytes，保证前端下载接口不 404）。
5. Redis/worker 异步评估状态和失败重试。

### H. Interview Schedule

当前状态：已完成基础切片。已支持前端 `frontend/src/api/interviewSchedule.ts` 需要的 parse、create、get、list、update、delete 和 status 路由；parse 当前先迁移 Java 规则解析，AI 邀请解析继续后置。

已完成：

1. `interview_schedule` SQLAlchemy model 和 Alembic 迁移 `20260624_0007_create_interview_schedule_table.py`。
2. `InterviewScheduleRepository` 支持 save、get、list、status 过滤、时间范围过滤、delete 和过期 PENDING 批量取消。
3. `InterviewScheduleService` 支持创建日程、更新日程、删除日程、状态流转、详情、列表和 `update_expired_interviews`。
4. 规则解析迁移 Java 的 Feishu/Tencent/Zoom 基础识别路径；Feishu/Tencent 在规则命中且 companyName、position、interviewTime 齐全时返回 `parseMethod=rule`。
5. `/api/interview-schedule/**` router 已接入 FastAPI：`parse`、`POST /`、`GET /`、`GET /{id}`、`PUT /{id}`、`DELETE /{id}`、`PATCH/PUT /{id}/status`。
6. 新增错误码 `9001` 对齐 Java `INTERVIEW_SCHEDULE_NOT_FOUND`。
7. `backend/tests/test_interview_schedule.py` 覆盖规则解析、CRUD、状态流转、过期取消、router 基础闭环和模型表契约。

待完成：

1. 接入真实 AI 邀请解析：复用现有 OpenAI-compatible client、PromptSanitizer 和结构化输出 wrapper。
2. 根据前端实际页面补手工验收：日历页创建、编辑、删除、状态切换和邀请文本解析。
3. 如需要生产级自动过期任务，再引入 Redis/worker 或应用启动后的调度器；当前只保留可测试的 service 方法。

### I. 语音面试

当前状态：已完成基础切片。已支持前端 `frontend/src/api/voiceInterview.ts` 的会话创建、详情、列表、结束、暂停/恢复、删除、消息列表、评估状态/生成，以及 `/ws/voice-interview/{sessionId}` 基础 WebSocket 连接。WebSocket 当前只做 welcome/asr_ready、文本 submit、占位追问和消息持久化，不接真实 ASR/TTS/音频生成。

已完成：

1. `voice_interview_sessions`、`voice_interview_messages`、`voice_interview_evaluations` SQLAlchemy model 和 Alembic 迁移 `20260624_0008_create_voice_interview_tables.py`。
2. `VoiceInterviewSessionRepository`、`VoiceInterviewMessageRepository`、`VoiceInterviewEvaluationRepository` 支持会话 CRUD、用户/状态列表、消息排序、消息计数、未回答问题回填和评估一对一保存。
3. `VoiceInterviewService` 支持 create/get/list/end/pause/resume/delete/messages/evaluation，并提供同步基础评估兜底，避免无 Redis worker 时前端评估页无限轮询。
4. `/api/voice-interview/**` router 已接入 FastAPI：sessions、end、pause、resume、messages、evaluation、delete。
5. `/ws/voice-interview/{sessionId}` 已接入基础 WebSocket：连接后返回 `welcome`、`asr_ready` 和开场 `text`；收到 `submit` 控制消息后保存用户回答并返回占位追问。
6. 新增错误码 `10001/10004/10006` 对齐 Java voice session/evaluation 错误。
7. `backend/tests/test_voice_interview.py` 覆盖 model contract、service 生命周期、同步评估、HTTP router 和 WebSocket 基础闭环。

待完成：

1. 接入真实 ASR：迁移 Java `QwenAsrService` 的 DashScope realtime WebSocket、VAD、重连和 final subtitle 行为。
2. 接入真实 TTS：迁移 Java `QwenTtsService` 的分片 WAV/PCM 下发，补 `audio_chunk`、`audio_complete` 和播放冷却语义。
3. 接入真实 LLM 追问：复用 Provider、Skill reference、阶段 prompt 和历史上下文，替换当前占位追问。
4. 接入 Redis/worker 异步评估：当前同步基础评估只用于无 worker 环境下让前端闭环。
5. 补暂停超时、断线恢复、阶段自动流转、清理 stale session 和真实前端手工验收。

### J. Java 后端退场准备

当前状态：退场准备中。已完成仓库入口说明和切换前置检查，但不删除 Java `app/`。当前 Python 后端仍复用 `app/src/main/resources` 中的 prompts、skills、配置语义和部分行为参考；语音面试、Redis worker、生产部署和真实环境验收还没有达到可以移除 Java 后端的程度。

已完成：

1. 明确 `backend/` 是 Python/FastAPI 迁移验证主后端，Java `app/` 是 legacy/reference。
2. `docker-compose.dev.yml` 已确认只启动 PostgreSQL、Redis、RustFS，本地可配合 Python 后端独立调试。
3. `AGENTS.md` 已补 Python 后端命令、目录、规则和测试入口。
4. `README.md` 已补 Python 后端本地启动命令，并标注 Java 后端不要与 Python 同时占用 `8080`。
5. 新增 `docs/java-backend-retirement-readiness.md`，用于记录删除/归档 Java 前的硬性准入条件。

退场前必须完成：

1. 全量 HTTP API 前端页面手工验收：Settings、Skill/JD、KnowledgeBase/RAG、RAG Chat、Resume、文字 Interview、Interview Schedule、Voice Interview。
2. 真实 PostgreSQL + pgvector + Redis + RustFS/S3 环境验收，包含 Alembic `upgrade head`、Provider DB bootstrap、embedding 检索和文件下载。
3. 真实 API Key 验收：JD 解析、Provider 测试、KnowledgeBase query、Resume 分析、文字 Interview 出题/评分、Interview Schedule AI 解析。
4. 语音面试真实 ASR/TTS/LLM 链路完成，WebSocket 二进制音频协议、字幕、`audio_chunk`、`audio_complete`、暂停/恢复、断线恢复和评估轮询通过前端验收。
5. Redis worker/Stream 或等价后台任务完成，覆盖异步简历分析、知识库向量化、面试评估、失败重试和幂等恢复。
6. Java 资源解耦完成：prompts、skills、voice opening、脚本和必要配置迁移到 Python 资源目录或明确保留为独立资源包。
7. Docker 生产部署切到 Python 后端：`docker-compose.yml`、后端 Dockerfile、健康检查、日志、OpenAPI 文档和环境变量说明全部更新。
8. 删除或归档策略确认：若删除 `app/`，必须先确认不再有 Python 代码、文档、Docker、CI 或前端流程依赖 Java 路径；若归档，则明确归档目录和不参与运行的约束。

推荐的切换验证命令：

```bash
cd /home/xuwenzheng/2_github/Agent开发/interview/oh-my-interview
docker compose -f docker-compose.dev.yml up -d

cd backend
uv sync --python 3.12
.venv/bin/python -m alembic -c alembic.ini upgrade head
.venv/bin/python -m pytest
.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8080
```

前端仍使用现有 Vite 代理，默认代理到 `http://localhost:8080`：

```bash
cd /home/xuwenzheng/2_github/Agent开发/interview/oh-my-interview/frontend
corepack enable
pnpm install
VITE_API_PROXY_TARGET=http://localhost:8080 pnpm dev
```

## 每阶段验证命令

Python 后端：

```bash
cd /home/xuwenzheng/2_github/Agent开发/interview/oh-my-interview/backend
uv sync --python 3.12
.venv/bin/python -m alembic -c alembic.ini upgrade head
.venv/bin/python -m pytest
.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8080
```

前端：

```bash
cd /home/xuwenzheng/2_github/Agent开发/interview/oh-my-interview/frontend
pnpm run build
```

手工验收优先顺序：

1. `GET /api/health`
2. `GET /api/interview/skills`
3. `GET /api/llm-provider/list`
4. 当前迁移模块对应页面打开和基础操作
