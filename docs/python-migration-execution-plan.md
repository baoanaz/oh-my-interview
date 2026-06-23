# interview-guide-Python 迁移执行计划

## 迁移总目标

在 `/home/xuwenzheng/2_github/Agent开发/interview/interview-guide-Python` 中，用 Python/FastAPI/LangChain/LangGraph 逐步替换 Java/Spring Boot/Spring AI 后端，同时保留现有 React 前端和 API 契约。迁移过程按可运行切片推进，每个切片都必须满足：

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
| 12 | 文字 Interview | 待开始 | 会话、题目、回答、追问、评分、报告 |
| 13 | Interview Schedule | 待开始 | 日程 CRUD、邀请解析、状态流转 |
| 14 | Voice Interview | 待开始 | WebSocket、ASR/TTS、音频协议、评估轮询 |
| 15 | Java 后端退场 | 待开始 | 全量 API 验证通过后再决定删除或归档 Java `app/` |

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
| WebSocket | FastAPI WebSocket | P2 | 待开始 |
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
| 7 | `frontend/src/api/interview.ts` | `/api/interview/**` | 创建会话、问题、答案、评估 |
| 8 | `frontend/src/api/interviewSchedule.ts` | `/api/interview-schedule/**` | 日程和邀请解析 |
| 9 | `frontend/src/api/voiceInterview.ts` | `/api/voice-interview/**` + WebSocket | 最后迁移，避免协议风险扩散 |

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

- 当前全量 `uv run pytest` 通过：92 passed。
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

- `uv run pytest` 通过：92 passed，仍有 1 个 Starlette TestClient deprecation warning。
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

- 当前全量 `uv run pytest` 通过：46 passed。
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
- `uv run pytest` 通过：46 passed。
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
15. `uv run pytest` 通过：92 passed；`uv run alembic -c alembic.ini upgrade head --sql` 可渲染 Provider、KnowledgeBase、VectorStore 三个迁移；`pnpm run build` 通过。

待完成：

1. 根据部署目标决定是否把当前本地存储替换或扩展为 RustFS/S3 兼容后端。
2. 明确旧 `.doc` 解析策略：继续返回可操作错误，或引入 tika/unstructured/libreoffice 转换链。
3. 真实 PostgreSQL + pgvector + 默认 embedding/chat provider 手工验收 `revectorize` 和 `query`。
4. 根据 Java `KnowledgeBaseQueryService` 补 query rewrite、history 和 no-result 细节。
5. `query/stream` 的事件协议、心跳和错误降级。
6. Redis/worker 异步向量化任务状态。
7. `rag_chat_graph`。

### G. Resume 和文字面试

1. 简历上传和解析。
2. 简历分析 graph。
3. 文字面试会话 graph。
4. 回答评估 graph。
5. 报告生成和导出。

### H. 语音面试

1. HTTP 配置接口完全迁移。
2. FastAPI WebSocket 消息协议兼容。
3. ASR/TTS 接入。
4. 暂停/恢复和音频状态机。
5. 评估轮询和报告复用。

## 每阶段验证命令

Python 后端：

```bash
cd /home/xuwenzheng/2_github/Agent开发/interview/interview-guide-Python/backend
uv sync --python 3.12
uv run pytest
uv run uvicorn app.main:app --host 0.0.0.0 --port 8080
```

前端：

```bash
cd /home/xuwenzheng/2_github/Agent开发/interview/interview-guide-Python/frontend
pnpm run build
```

手工验收优先顺序：

1. `GET /api/health`
2. `GET /api/interview/skills`
3. `GET /api/llm-provider/list`
4. 当前迁移模块对应页面打开和基础操作
