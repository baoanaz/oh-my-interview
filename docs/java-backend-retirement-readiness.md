# Java 后端退场准备清单

本文记录 Python/FastAPI 后端替换 Java/Spring Boot 后端前的准入条件。当前结论：`app/` 暂不删除。它仍是行为、资源和部署参考，直到 Python 后端完成真实环境验收和资源解耦。

## 当前切换边界

- 当前迁移主后端：`backend/`
- 当前 legacy/reference 后端：`app/`
- 前端保持不迁移：`frontend/`
- 本地依赖服务：`docker-compose.dev.yml`，只启动 PostgreSQL、Redis、RustFS
- 默认后端端口：`8080`
- Python OpenAPI 文档：`http://localhost:8080/docs`

Java `app/` 仍被间接依赖：

- Python 仍读取 `app/src/main/resources/prompts/` 中的 Prompt 模板。
- Python 仍读取 `app/src/main/resources/skills/` 中的 Skill 和 reference 资源。
- 迁移计划仍以 Java Controller、Entity、Service、ErrorCode 为字段和行为参考。
- `docker-compose.yml`、README 的完整部署路径仍以 Spring Boot 后端为主。

## 已可用的 Python 后端切片

- FastAPI 基础骨架、统一 `Result`、全局异常和健康检查。
- Skill、LLM Provider、数据库基础层、文件存储和解析。
- KnowledgeBase/RAG query 基础闭环、RAG Chat 基础流式消息。
- Resume 上传/分析/CRUD 基础闭环。
- 文字 Interview 会话、答案、完成、历史详情和基础报告。
- Interview Schedule 规则解析、CRUD、状态流转和过期取消。
- Voice Interview HTTP 会话管理、基础 WebSocket、消息持久化和同步基础评估。

## 不能删除 Java 的阻塞项

1. 真实 ASR/TTS/LLM 语音链路未完成。
   当前 `/ws/voice-interview/{sessionId}` 只支持基础连接、文本 submit、占位追问和消息持久化；还没有真实 DashScope ASR、TTS 音频分片、`audio_chunk`、`audio_complete`、暂停超时、断线恢复和弱网策略。

2. Redis worker/Stream 未完成。
   Java 里的异步简历分析、知识库向量化、评估报告、失败重试和 pending 恢复语义还没有完整 Python worker 替代。

3. 真实基础设施验收未完成。
   需要用 PostgreSQL + pgvector + Redis + RustFS/S3 验证 Alembic、Provider bootstrap、embedding、文件下载、向量检索和配置加密。

4. 真实模型 API 验收未完成。
   需要实际 API Key 验证 JD 解析、KnowledgeBase query、Resume 分析、文字 Interview 出题和评估、Interview Schedule AI 解析、Voice Interview 追问。

5. 生产部署仍指向 Java。
   `docker-compose.yml` 和 Java `app/Dockerfile` 仍是完整部署路径。Python 后端 Dockerfile、健康检查、日志、环境变量、OpenAPI 文档和 compose 服务尚未替换。

6. 资源尚未解耦。
   Prompt、Skill、voice opening、脚本和部分配置还在 Java resources 目录。删除 `app/` 会破坏 Python 运行时资源读取。

7. 前端页面未全量手工验收。
   需要逐页验证 Settings、Skill/JD、KnowledgeBase/RAG、RAG Chat、Resume、文字 Interview、Interview Schedule、Voice Interview。

## 切换验证命令

启动依赖服务：

```bash
cd /home/xuwenzheng/2_github/Agent开发/interview/oh-my-interview
docker compose -f docker-compose.dev.yml up -d
```

启动 Python 后端：

```bash
cd /home/xuwenzheng/2_github/Agent开发/interview/oh-my-interview/backend
uv sync --python 3.12
.venv/bin/python -m alembic -c alembic.ini upgrade head
.venv/bin/python -m pytest
.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8080
```

启动前端：

```bash
cd /home/xuwenzheng/2_github/Agent开发/interview/oh-my-interview/frontend
corepack enable
pnpm install
VITE_API_PROXY_TARGET=http://localhost:8080 pnpm dev
```

基础接口验收：

```bash
curl http://localhost:8080/api/health
curl http://localhost:8080/api/interview/skills
curl http://localhost:8080/api/llm-provider/list
```

## 删除或归档准入

只有全部条件满足后，才能进入 Java 后端删除或归档决策：

1. Python 后端全量测试通过，Alembic 可在真实 PostgreSQL 执行到 head。
2. 前端所有页面对 Python 后端完成手工验收。
3. 真实模型、真实 pgvector、真实 Redis、真实 RustFS/S3 验收通过。
4. 语音面试真实 ASR/TTS/LLM 音频协议通过前端验收。
5. Redis worker 或等价后台任务完成并覆盖失败重试和幂等恢复。
6. Python 后端 Docker/compose/环境变量/健康检查文档完成。
7. 所有 Python 代码和文档不再引用 `app/src/main/resources` 作为运行时资源。
8. 明确选择删除或归档：删除前检查无依赖；归档前标注不参与运行。

## 当前建议

继续推进 Python 后端缺口，而不是删除 Java：

1. 先做真实 PostgreSQL + pgvector + Provider DB-backed 手工验收。
2. 再做真实 API Key 下的 JD、RAG、Resume、文字 Interview 和 Interview Schedule AI 验收。
3. 之后补 Redis worker 和 Voice Interview 真实 ASR/TTS/LLM。
4. 最后再处理 Docker 生产部署切换和 Java resources 解耦。
