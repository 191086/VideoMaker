# AGENTS.md — 算法片场（Algorithm Studio）

AI 算法内容视频创作工作台：输入算法主题 → AI 策划 / 脚本 / 分镜（Scene DSL）→ 工作台预览编辑 → AI 配音（edge-tts）→ Remotion 渲染 + FFmpeg 拼接导出 1080×1920 MP4。第一阶段垂直切片已打通。

深入资料：`docs/PRD.md`（产品定义）、`docs/tech-stack.md`（选型与架构决策，含已知事项清单）、`README.md`（启动与验收流程）。

## 常用命令

| 用途 | 命令 |
|---|---|
| 前端 + 后端 dev | `pnpm dev`（web :3000 + api :8000） |
| Celery worker | `pnpm worker`（导出任务） |
| TS 侧 build / typecheck / lint | `pnpm build` / `pnpm typecheck` / `pnpm lint` |
| 后端测试 / lint | `cd apps/api && uv run pytest`；`uv run ruff check app tests` |
| 数据库迁移 | `uv run alembic upgrade head`；新增：`uv run alembic revision --autogenerate -m "..."` |
| 本地基础设施 | `scripts/services.sh start\|stop\|status\|setup`（Homebrew 跑 PG / Redis / MinIO，**本机不用 Docker**） |
| Remotion Studio | `pnpm render:studio` |
| 全链路验收 | `cd apps/api && uv run python -m scripts.acceptance`（真实 LLM，约 5 分钟） |

Node ≥22 + pnpm@10；Python 3.12 由 uv 管理（`uv sync` 装依赖，`package = false` 直接源码运行）。后端配置在 `apps/api/.env`（模板 `.env.example`）；`LLM_API_KEY` 为空时自动回退确定性 Mock 导演。

## 结构与依赖方向（只能单向）

```text
apps/web（Next.js 16 SPA，页面全为 client component）──► packages/animation ──► packages/scene-dsl
apps/render（Remotion 4 合成）────────────────────────────────┘
apps/api（FastAPI + SQLAlchemy async + Celery；Python，独立）
```

1. `packages/*` 不得依赖 `apps/*`；`animation` 不得依赖 `remotion` 或 `next`。
2. `SceneRenderer`（`packages/animation`）是 `time`（秒）的纯函数：web 画布预览与 Remotion 成片消费同一实现，改动必须保证两边都可运行。
3. 包以 TS 源码分发（`main` 指向 `src/index.ts`），由消费方转译（web 侧经 `transpilePackages`），无构建产物。

## Scene DSL 双侧同步（最容易踩的坑）

- 事实来源：`packages/scene-dsl/src/schema.ts`（zod）；Python 镜像：`apps/api/app/schemas/scene.py`（pydantic）。**任一侧改动必须手工同步另一侧**，两侧均有测试（`tests/test_scene_schema.py`）。
- 新增元素 / 动画：在 `schema.ts` 的 `ELEMENT_PROP_SCHEMAS` + `elementSchema` 登记 Schema，在 `animation` 实现组件并 `registerElement` 注册。
- 时间单位一律秒；fps 固定 30（`apps/render/src/SceneComposition.tsx`）；改 Schema 时同步提升 `DSL_VERSION`。
- 校验失败返回 `[{ path, message }]`，该结构会直接回传给 LLM 做修复重试（最多 3 次），不要改变其形状。
- 组件在自身局部坐标系以 (0,0) 为左上角绘制；位移 / 缩放（以中心为原点）/ 透明度由 `SceneRenderer` 统一施加。

## 其他关键约定与已知坑

- **JSON 列**：SQLAlchemy 不跟踪 `shot.scene` 的原地修改——更新必须整体重新赋值（见 `app/services/projects.py` 的 `_sync_scene_duration` 及回归测试）。
- **数据模型**：Project 1:N Shot 1:N SceneVersion（每次 AI 生成、AI 修改、用户修改都留版本）；RenderJob 分镜片段按内容哈希缓存于 `renders/shots/`，改一个分镜只重渲一个；修改旁白后旧配音与字幕自动失效。
- **Next.js**：SPA 模式（`cacheComponents: false`）；`next.config.ts` 已设 `agentRules: false` 以免在子目录生成冲突的 AGENTS.md，不要重新打开。
- shadcn/ui 为手工落地配置（在线 init 超时）；工作台 UI 目前是手写 Tailwind 组件（`apps/web/src/components/ui.tsx`）。
- LLM 走 OpenAI 兼容接口（httpx，超时 240s、超时/5xx/429 退避重试 2 次）；AI 编排是轻量自研工作流（pydantic + 显式步骤函数），暂不引入 LangGraph。
- `image` 元素经 SVG `<image>` 加载远程 URL，Remotion 不等待图片加载完成，正式使用需接 `delayRender`。
- ruff 行宽 100；`app/services/prompts.py`、`catalog.py`、`scripts/acceptance.py` 豁免 E501（自然语言长文本）。
