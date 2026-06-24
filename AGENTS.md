# AI Interview Platform Agent Rules

当前仓库正在从 Spring Boot 4.1.0 + Java 21 + Spring AI 2.0.0 迁移到 Python 3.12 + FastAPI 后端，React 前端保持不变。`backend/` 是迁移验证主后端；Java `app/` 在全量替换前继续作为行为、资源和部署参考，不能直接删除。

本文件是跨工具 Agent 入口，只放长期有效、代码里不容易直接推断、猜错会影响结果的规则。更细的目录规则放在 `.claude/rules/`，需要时再读取。

## Tech Stack

- Active backend: Python 3.12 / FastAPI / uv / SQLAlchemy 2.x / Alembic / Pydantic
- Legacy backend reference: Spring Boot 4.1.0 / Java 21 / Gradle / Spring AI 2.0.0
- Database: PostgreSQL + pgvector，向量维度 1024，距离类型 COSINE
- Cache & async: Redis / Redis Stream 目标方案；Python worker 尚未全量接入
- Storage & parsing: RustFS/S3 目标方案；当前 Python 已有本地文件存储和基础解析
- Mapping & export: Pydantic schema + mapper function；PDF 正式导出尚未全量替换
- Frontend: React 18 / TypeScript / Vite / TailwindCSS 4，代码在 `frontend/`

## Commands

Python 后端迁移验证：

```bash
cd backend
uv sync --python 3.12
.venv/bin/python -m pytest
.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8080
```

Java 后端仅作为 legacy/reference 验证路径：

```bash
./gradlew :app:compileJava
./gradlew :app:test --no-daemon
./gradlew :app:bootRun
```

```bash
cd frontend && pnpm run dev
cd frontend && pnpm run build
```

```bash
docker compose -f docker-compose.dev.yml up -d
```

## Project Structure

- `backend/app/`: Python FastAPI 迁移后端，包含 `api/`、`services/`、`repositories/`、`models/`、`schemas/`、`ai/`、`core/`。
- `backend/alembic/`: Python 后端数据库迁移。
- `backend/tests/`: Python 后端 pytest 测试。
- `app/src/main/java/interview/guide/common/`: 通用能力，包括限流、AI 调用、异步模板、配置、异常、统一响应。
- `app/src/main/java/interview/guide/infrastructure/`: 技术基础设施，包括文件、导出、Redis、MapStruct 映射。
- `app/src/main/java/interview/guide/modules/`: 业务模块，每个模块自包含 MVC 分层。
- `app/src/main/resources/prompts/`: StringTemplate Prompt 模板。
- `frontend/src/`: React 前端页面、组件、API 客户端和类型定义。

## Architecture

- Python 后端遵循 `Router -> Service -> Repository`，Router 只做路由、校验和委托。
- Service 承担业务编排；SQLAlchemy session 边界要保持清晰，LLM、S3、外部 HTTP 调用不得包在数据库事务内。
- Repository 封装 SQLAlchemy 查询和持久化，不要在 Router 中直接拼业务查询。
- Java 后端仍按 `Controller -> Service -> Repository` 理解，用于对齐行为和资源。
- 基础设施能力优先放在 `common/` 或 `infrastructure/`，不要散落到业务 Service。
- 对外响应统一使用 `Result` 契约，普通 HTTP API 返回 HTTP 200 + `{ code, message, data }`，禁止直接返回 Entity/ORM model。

## Backend Rules

- Python 业务异常使用 `BusinessError(ErrorCode.XXX, "描述信息")`。
- FastAPI 全局异常处理返回 HTTP 200 + `Result.error(code, message)`；SSE、WebSocket、文件下载是例外。
- 请求/响应体放在 `backend/app/schemas/`，字段名保持前端契约大小写。
- ORM model 放在 `backend/app/models/`，不要直接返回给前端。
- Java 参考实现中的业务错误码、字段、状态流转要优先对齐，再做 Python 生态实现。

## AI And Async Rules

- Python 获取聊天模型统一走 `LlmProviderService.get_runtime_config` 和 OpenAI-compatible client。
- 结构化输出统一走 Python `StructuredOutputInvoker`，不要在业务代码里复制重试逻辑。
- Prompt 模板迁移期间可继续读取 `app/src/main/resources/prompts/`，后续资源解耦前不要移动 Java 资源。
- LLM、S3、外部 HTTP 调用不得放在数据库事务内。
- Redis Stream/worker 尚未全量接入；新增异步流程前先补任务状态、重试和幂等测试。
- 异步处理前先校验实体是否存在；实体已删除时 ACK 丢弃。
- 限流尚未迁移到 Python；不要手写散落的 Redis 限流逻辑。

## Config And Data

- Python 配置集中在 `backend/app/core/config.py`、根目录 `.env` 和数据库 Provider 配置。
- Java legacy 配置集中在 `application.yml`、`.env` 和 `@ConfigurationProperties` 类中。
- API Key、数据库密码等敏感信息只放 `.env`，不得提交到 Git。
- 不要在 Service 中散落硬编码配置。
- 本地默认后端端口是 `8080`：`server.port: ${SERVER_PORT:8080}`。
- Python schema 变更必须补 Alembic migration；生产环境不能依赖自动建表。

## Frontend Rules

- API 调用集中在 `frontend/src/api/`，复用 `request.ts` 的 Axios 实例。
- 类型定义放在 `frontend/src/types/`，不要在页面里重复定义共享接口。
- 页面放在 `frontend/src/pages/`，可复用 UI 放在 `frontend/src/components/`。
- 路由常量放在 `frontend/src/constants/routes.ts`。
- 组件交互优先使用现有设计语言和 `lucide-react` 图标。

## Testing

- Python 后端测试使用 pytest 和 FastAPI TestClient。
- 改 Python 后端公共能力时至少运行 `cd backend && .venv/bin/python -m pytest`。
- 改 Java legacy 后端时至少运行 `./gradlew :app:test --no-daemon`。
- 改前端时至少运行 `cd frontend && pnpm run build`。

## Never Do

- Python 业务失败不要抛裸 `Exception`，使用 `BusinessError`；Java legacy 业务失败继续使用 `BusinessException`。
- 不要直接返回 ORM model 或 Java Entity 给前端。
- 不要把配置读取散落在 Service 中。
- 不要在事务内调用 LLM、S3 或外部 HTTP。
- 不要让事务边界依赖同类内部调用或隐式副作用。
- 不要 `catch (Exception e) {}` 静默忽略。
- 不要循环调用 DB，优先批量查询或批量写入。
- 不要硬编码密钥、Token、数据库密码。
- 不要随手创建无约束线程池或后台任务；需要异步能力时先明确 worker、重试、幂等和关闭流程。

## More Rules

- Python 迁移计划：`docs/python-migration-execution-plan.md`
- Java 退场准入：`docs/java-backend-retirement-readiness.md`
- 后端 Java 细则：`.claude/rules/backend.md`
- AI、限流、异步细则：`.claude/rules/ai-and-async.md`
- 前端细则：`.claude/rules/frontend.md`
