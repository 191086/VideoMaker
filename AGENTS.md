# AGENTS.md — VideoMaker

AI 算法内容视频创作工作台：输入算法主题 → AI 策划 / 脚本 / 分镜（Scene DSL）→ 工作台预览编辑 → AI 配音（edge-tts）→ Remotion 渲染 + FFmpeg 拼接 → 导出 1080×1920 MP4。

详细文档：产品定义 `docs/PRD.md`；技术栈与架构决策 `docs/tech-stack.md`；启动与验收流程 `README.md`。本仓库只维护根级这一份 agent 指令，不创建嵌套副本。

## 仓库结构

pnpm monorepo（`apps/*` + `packages/*`），Node ≥ 22，Python 3.12（uv 管理）。

| 目录 | 职责 |
|---|---|
| `apps/web` | Next.js 创作工作台（React 19 + Tailwind 4），端口 3000 |
| `apps/api` | FastAPI 业务服务 + Celery worker，端口 8000；代码在 `app/{api,services,schemas,models,workers,db,core}` |
| `apps/render` | Remotion 合成：分镜 Scene + 配音 + 字幕 → MP4 |
| `packages/scene-dsl` | Scene DSL zod Schema（TS），前后端契约的唯一事实来源 |
| `packages/animation` | 动画组件注册表 + `SceneRenderer` + 字幕层，web 预览与成片共用 |
| `scripts/services.sh` | Homebrew 本地服务管理（PostgreSQL / Redis / MinIO），本仓库不用 Docker |

## 常用命令

| 命令 | 用途 |
|---|---|
| `pnpm dev` | web :3000 + api :8000 并行启动 |
| `pnpm worker` | Celery worker（导出任务：Remotion 渲染 + FFmpeg 拼接） |
| `pnpm typecheck` / `pnpm lint` / `pnpm build` | 全 workspace 类型检查 / lint / 构建 |
| `pnpm --filter @videomaker/api test` | 后端 pytest 全量（`uv run pytest -q`：unit + integration + e2e） |
| `pnpm --filter @videomaker/api test:unit` / `test:integration` / `test:e2e` | 只跑某一层（`uv run pytest -q -m <layer>`） |
| `pnpm --filter @videomaker/api check` | ruff check + ruff format --check + `import app.main` 冒烟（含 migrations） |
| `pnpm --filter @videomaker/api migrate` | 应用数据库迁移（`alembic upgrade head`） |
| `pnpm --filter @videomaker/api db:revision "message"` | autogenerate 新迁移 |
| `pnpm render:studio` | Remotion Studio 预览合成 |
| `scripts/services.sh start / stop / status` | 本地 PG / Redis / MinIO |

后端命令也可 `cd apps/api && uv run ...` 直接执行。LLM 连通性冒烟：`uv run python -m scripts.llm_smoke`；第一阶段验收全流程：`uv run python -m scripts.acceptance`（真实 LLM，约 5 分钟）。

## 关键规则

### Scene DSL（前后端契约）

- `packages/scene-dsl/src/schema.ts` 是唯一事实来源；修改它时必须同步 `apps/api/app/schemas/scene.py` 的 Python 校验模型，并提升 `DSL_VERSION`。
- 新增元素组件需登记四处：`ELEMENT_PROP_SCHEMAS`、`elementSchema` 联合类型、`packages/animation` 的组件实现、`apps/api/app/schemas/scene.py`。
- 时间字段单位统一为「秒」，fps 固定 30（`apps/render` 的 `FPS`），画布 1080×1920。
- 校验入口 `parseScene()` / `validate_scene()`，失败返回 `[{ path, message }]`；该结构可直接回传给 LLM 修复，最多 3 次，超限保留上一个可用版本。

### 渲染与预览

- web 预览与 Remotion 成片必须共用 `packages/animation` 的 `SceneRenderer` 与字幕层；不要在 `apps/web` 或 `apps/render` 内另写渲染逻辑。
- 分镜旁白修改后，旧配音与字幕自动失效，需重新配音；不要绕过该状态判断。

### LLM

- LLM 只产出符合 Scene DSL 的 JSON，不生成可执行代码；提示词集中在 `apps/api/app/services/prompts.py`。
- `LLM_API_KEY` 为空时自动切换确定性 Mock 导演，全链路可不依赖真实 key 开发测试；`llm_provider` 字段标明来源。
- 视觉自检回路（`POST /api/shots/{id}/ai-refine`）：渲染静帧 → 多模态模型评审（`{score, verdict, issues[]}`）→ 按问题修改 → 复评，达标即停且只保留评分更高的版本。回路在 `Director.refine_scene`，静帧靠 `render_still` 复用预构建 bundle；评审清单改 `CRITIQUE_SYSTEM`，不要另写第二套评审逻辑。

### 测试（apps/api/tests）

- 按目录分三层，标记由 `tests/conftest.py` 按目录自动打上：`unit/` 纯逻辑无 I/O；`integration/` 单个路由 → 服务层 → 测试库；`e2e/` 创作主流程（建项目 → 策划 → 脚本 → 分镜 → AI 优化）。新测试按此归位，不要在 `tests/` 根目录直接加文件。
- `conftest.py` 强制 `LLM_PROVIDER=mock`，任何测试都不得调用真实 LLM / edge-tts / Remotion；这些外部环节由 `scripts/acceptance.py` 人工验收。
- integration / e2e 使用独立测试库 `videomaker_test`（每次会话重建，测试间按事务回滚隔离），PG 不可达时自动跳过；需要写库的 fixture 用 `db`，走 HTTP 用 `client`。
- API 侧数据库依赖只有 `app/api/deps.py` 的 `get_db` 一处，测试通过 `dependency_overrides` 整体替换；不要再新增第二个 `get_db`。

### 数据库与持久化

- Schema 变更一律走 Alembic 迁移；不要手改已应用的迁移文件，需要变更就新增迁移。
- SQLAlchemy 不跟踪 JSON 列的原地修改：更新 `shot.scene` 必须整体重新赋值（见 `_sync_scene_duration` 及回归测试 `tests/unit/test_shot_sync.py`）。

### 工具链与环境

- JS/TS 一律 pnpm（勿用 npm / yarn）；workspace 内部依赖写 `workspace:*`。
- Python 一律 `uv run`，勿直接用 pip。
- 本地依赖服务用 `scripts/services.sh` 管理，不使用 Docker / docker-compose。
- `apps/api/.env` 从 `.env.example` 复制，已被 gitignore；不要提交任何密钥。

## 完成前验证

1. TS 侧改动：`pnpm typecheck && pnpm lint`。
2. Python 侧改动：`pnpm --filter @videomaker/api test && pnpm --filter @videomaker/api check`。
3. 改了 Scene DSL、动画组件或渲染管线：`pnpm render:studio` 目视确认，必要时跑 `uv run python -m scripts.acceptance` 验收全流程。
