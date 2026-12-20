# VideoMaker

AI 算法内容视频创作工作台。产品定义见 `docs/PRD.md`，技术栈与架构决策见 `docs/tech-stack.md`。

当前进度：**第一阶段垂直切片已打通**——输入算法主题 → AI 策划 / 脚本 / 分镜（Scene DSL）→ 工作台预览与编辑（撤销重做、元素参数、AI 自然语言修改、字幕）→ AI 配音（edge-tts）→ Remotion 渲染 + FFmpeg 拼接 → 导出 1080×1920 MP4。

## 仓库结构

```text
apps/web        Next.js 创作工作台（SPA）：项目列表、分镜、画布预览、检查器
apps/api        FastAPI 业务服务 + Celery worker（Python 3.12，uv 管理）
apps/render     Remotion 合成：Scene + 旁白音频 + 字幕 → 分镜 MP4
packages/scene-dsl   Scene DSL Schema（zod）与 TS 类型；tokens/design-tokens.json 设计令牌（TS / Python 共用）
packages/animation   动画组件注册表 + SceneRenderer + 字幕层（web 预览与成片同源）
scripts/services.sh  Docker 本地服务管理（PostgreSQL / Redis / MinIO + 开发容器）
```

## 首次启动

前置：Docker Desktop（或 Docker Engine + Docker Compose v2）。不需要在宿主机安装 Node / Python / FFmpeg 或任何其他系统库。

```bash
# 1. 构建开发镜像（Node 22 + pnpm + Python 3.12 + FFmpeg + Cairo/Pango），
#    并把 Node / Python 依赖安装进命名卷
scripts/services.sh setup

# 2. 启动 PostgreSQL / Redis / MinIO / API / Web / Worker（API 启动时自动执行 Alembic 迁移）
scripts/services.sh start

# 3.（可选）配置 LLM_API_KEY，然后重启 API
#    编辑 apps/api/.env 后执行：scripts/services.sh restart
```

打开 `http://localhost:3000`：新建项目 → 生成策划 → 生成脚本 → 生成分镜 → （可选）AI 配音 → 导出 MP4。API 文档在 `http://localhost:8000/docs`。

### Docker 环境说明

- 一个镜像覆盖全部工具链：Node 22 + pnpm 10、Python 3.12（uv）、FFmpeg、Cairo / Pango；依赖安装拆成三个一次性服务：`deps-node` / `deps-python`（必需）与 `deps-browser`（Remotion Chrome Headless Shell，带 3 次重试）。
- Chrome 下载源（remotion.media）偶发不可达：失败只影响需要浏览器的环节（导出 MP4、Remotion Studio、AI 优化静帧），不阻塞 api / web / worker 启动；网络恢复后执行 `docker compose run --rm deps-browser` 补装。
- 源码以 bind mount 挂载到 `/app`，`uvicorn --reload` 与 `next dev` 直接热重载；`node_modules`、`.venv`、`.next` 用命名卷隔离，避免宿主机与容器平台的二进制混用。
- 数据库 / 对象存储数据在命名卷 `pgdata` / `miniodata` 中，`scripts/services.sh stop` 保留数据，`reset` 才会清空（`reset` 只作用于当前 compose 项目，需确认，`--yes` 跳过）。
- 端口默认：Web `3000`、API `8000`、PostgreSQL `5432`、Redis `6379`、MinIO `9000`（控制台 `9001`）、Remotion Studio `3002`（可选 profile）。全部可用环境变量覆盖：`WEB_PORT` / `API_PORT` / `POSTGRES_PORT` / `REDIS_PORT` / `MINIO_PORT` / `MINIO_CONSOLE_PORT` / `STUDIO_PORT`。
- **多 worktree 并行**：compose 项目名默认取仓库目录名，不同 worktree 天然隔离；并行跑多套时再配合端口覆盖（或直接设 `COMPOSE_PROJECT_NAME`），`status` / `reset` 不会串到其他 project。
- `apps/api/.env` 只用于 LLM / TTS 等个人配置；PG / Redis / MinIO 的容器内地址由 compose 注入。

### 配置 LLM

编辑 `apps/api/.env`：

```dotenv
LLM_PROVIDER=auto                                   # auto：有 key 走真实接口，否则使用 mock 导演
LLM_BASE_URL=https://open.bigmodel.cn/api/paas/v4   # OpenAI 兼容接口（默认智谱 GLM）
LLM_API_KEY=<你的 key>
LLM_MODEL=glm-5.3-flash
LLM_VISION_MODEL=                                   # 「AI 优化这一镜」评审静帧用的多模态模型，留空沿用 LLM_MODEL
TTS_VOICE=zh-CN-XiaoxiaoNeural                      # xiaoxiao / xiaoyi / yunxi / yunyang
```

验证连通性（会真实调用一次策划与一个分镜场景）：

```bash
scripts/services.sh exec sh -c "cd apps/api && uv run python -m scripts.llm_smoke"
```

跑第一阶段验收（「梯度下降」→ 策划 → 脚本 → 分镜 → 配音 → 导出 MP4，约 5 分钟）：

```bash
scripts/services.sh exec sh -c "cd apps/api && uv run python -m scripts.acceptance"                # 全新项目
scripts/services.sh exec sh -c "cd apps/api && uv run python -m scripts.acceptance --resume <id>"  # 从已有项目继续
```

真实 LLM 的典型耗时（glm-5.3-flash）：策划 ~20s、脚本 ~40s、6 个分镜并发 ~4 分钟、配音 ~30s、导出 ~40s。

没有 key 时系统自动使用 **Mock 导演**（界面上会标注），可完整跑通全链路，便于开发与测试。

## 日常开发

```bash
scripts/services.sh start     # 首次 setup 之后，日常只需 start
scripts/services.sh logs      # 跟踪 API / Web / Worker 日志
scripts/services.sh shell     # 进入 /app 的容器 shell
```

代码改动通过 bind mount + 热重载直接生效。所有 `pnpm` / `uv` 命令都在容器内执行，例如：

```bash
scripts/services.sh exec pnpm typecheck
scripts/services.sh exec pnpm lint
scripts/services.sh exec pnpm build
scripts/services.sh exec sh -c "cd apps/api && uv run pytest -q"
scripts/services.sh exec sh -c "cd apps/api && uv run ruff check app tests migrations"
```

| 命令 | 说明 |
|---|---|
| `scripts/services.sh start` / `stop` / `restart` | 启动 / 停止 / 重启开发环境（PG / Redis / MinIO / API / Web / Worker） |
| `scripts/services.sh status` / `logs` | 查看容器与健康状态 / 跟踪日志 |
| `scripts/services.sh shell` / `exec <命令>` | 进入容器 shell / 在容器内执行命令 |
| `scripts/services.sh reset` | 删除容器与数据卷（清空数据库与 MinIO，谨慎；先确认项目名，`--yes` 跳过确认） |
| `scripts/services.sh exec pnpm build` / `pnpm typecheck` / `pnpm lint` | 构建、类型检查、lint |
| `scripts/services.sh exec sh -c "cd apps/api && uv run pytest -q"` | 后端测试（unit / integration / e2e，后两层需要 PG）；`-m unit` 只跑单元测试 |
| `scripts/services.sh exec sh -c "cd apps/api && uv run python -m scripts.acceptance"` | 第一阶段验收全流程（真实 LLM） |
| `scripts/services.sh exec sh -c "cd apps/api && uv run alembic revision --autogenerate -m '...'"` | 新增数据库迁移 |
| `docker compose --profile studio up -d studio` | Remotion Studio：`http://localhost:3002` |

## 工作流与数据

```text
Project ──1:N── Shot（分镜：旁白 / 画面描述 / 当前 Scene DSL / 配音 / 字幕）
                    └──1:N── SceneVersion（每次 AI 生成、AI 修改、用户修改都留版本）
Project ──1:N── RenderJob（导出任务；分镜片段按内容哈希缓存，改一个分镜只重渲一个）
```

- LLM 只产出受 Schema 约束的 Scene JSON；校验失败时把字段错误回传给 LLM 修复，最多 3 次，超限保留上一个可用版本。
- 画布预览与成片使用同一个 `SceneRenderer`（`packages/animation`），字幕层同样共用，保证预览一致。
- 分镜旁白修改后，旧配音与字幕自动失效，需要重新配音。
- **视觉自检回路**：工作台「AI 修改」页签的「AI 优化这一镜」把当前分镜渲染成 3 帧静帧（复用预构建 bundle），交给多模态模型按可读性 / 层级 / 构图 / 内容一致性 / 节奏打分并列出问题，再按问题修改、复评。达标即停，只保留评分更高的版本（`REFINE_MAX_ROUNDS`、`REFINE_SCORE_THRESHOLD` 可调）。

## Scene DSL

最小示例与字段说明见 `packages/scene-dsl/src/schema.ts`（TS，前端与渲染引擎的事实来源）与 `apps/api/app/schemas/scene.py`（Python 校验镜像）。校验入口：`parseScene()` / `validate_scene()`，失败时返回 `[{ path, message }]`。

**布局原型优先**：`Scene DSL 1.1` 起支持 `layout` 字段。LLM 只选择原型（`hero_statement` / `curve_annotation` / `bar_comparison` / `pipeline` / `token_attention`）并填写内容槽位，坐标、字号、间距、注释落点由 `packages/animation` 的原型实现计算；服务端在 LLM 输出进入系统时物化为元素并跑布局 lint（安全区 / 重叠 / 文本溢出 / 字号 / 对比度），失败时复用 `[{ path, message }]` 回传修复。旧的绝对坐标 `elements` 保留为 escape hatch。

**语义化编辑**：工作台「布局」页签可切换原型、调整信息密度（compact / normal / comfortable）、编辑 slots 后重新展开；元素页可锁定元素，AI 修改会强制保留锁定元素及其动画。项目级 `style_preset`（配色 / 字号缩放 / 动效强度）挂到 Project，生成新分镜时注入 Scene。

**设计令牌**：`Scene DSL 1.2` 起所有视觉值来自设计令牌，唯一事实来源是 `packages/scene-dsl/tokens/design-tokens.json`（颜色、字阶、间距 / 圆角 / 描边、缓动 / 时长刻度），TS 与 Python 读同一份文件。DSL 的颜色字段写令牌名（`"accent"`、`"muted"`）或 `#RRGGBB`，`fontSize` 写字阶名（`"title"`）或像素值；`SceneRenderer` 在渲染时按 `scene.style` 解析并注入每个组件，所以换一套配色即时作用于全片（包括 AI 生成的绝对坐标元素），字号缩放与动效强度则在物化时烙入、需「应用到全部分镜」重新物化。LLM 目录（`catalog.token_reference()`）直接由令牌文件生成。

**旁白对齐**：edge-tts 以 `WordBoundary` 合成，词级时间戳写入 `Shot.narration_cues`；字幕按真实语音边界聚合，动画可用 `at: "word:梯度"`（可带 `+0.3` 偏移）把窗口锚定到真实语音时间。

**视觉回归**：`scripts/services.sh exec pnpm --filter @videomaker/render visual` 渲染 13 个 golden scene（布局原型 + 绝对坐标 + 文本溢出 + 令牌驱动的非默认配色）并与 baseline 做 pixelmatch 对比，差异像素 > 0.1% 即失败。baseline 与 Linux 字体 / CPU 架构环境绑定，按架构分目录（`golden/baselines/linux-amd64`、`linux-arm64`）：`visual:update` 只允许在开发容器内执行（容器外需 `--force`），全量更新时自动写 `provenance.json` 记录字体 / Chrome / Remotion 版本，随 baseline 一起提交。

可用元素：`text` `formula` `bounding_box` `shape` `arrow` `coordinate_system` `function_curve` `flowchart` `bar_chart` `matrix` `image`；动画：`move` `scale` `fade_in` `fade_out` `highlight` `draw` `text_change`。

```json
{
  "scene_id": "shot_001",
  "title": "IoU 基本原理",
  "duration": 8,
  "canvas": { "width": 1080, "height": 1920, "background": "background" },
  "layout": {
    "archetype": "hero_statement",
    "slots": { "headline": "IoU 越大，检测框越准", "sub": "交并比 = 交集面积 / 并集面积" }
  },
  "elements": []
}
```

`"background"` 是颜色令牌名：也可以写 `"#0E1116"` 这类具体色值，但令牌名会随项目配色一起变化，全片风格才一致。
