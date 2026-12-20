# VideoMaker 技术栈决策

> 决策日期：2026-12-16 · 依据：`docs/PRD.md` §9 技术架构建议 · 状态：已落地为仓库脚手架

## 1. 决策结论

**沿用 PRD §9.2 的推荐方案（方案 A），以 pnpm monorepo 组织：**

- 前端：Next.js（SPA 模式）+ React + TypeScript + Tailwind CSS + shadcn/ui
- 动画/渲染：React/SVG 动画组件（自研，同源渲染）+ Remotion 视频合成 + Manim 数学动画 + FFmpeg 后处理
- 后端：Python + FastAPI，SQLAlchemy + PostgreSQL，Celery + Redis，MinIO 对象存储
- 本地基础设施：**统一用 Docker Compose**，PostgreSQL / Redis / MinIO 与 Node / Python / FFmpeg / Cairo / Pango 全部跑在容器内，不依赖宿主机包管理器

备选方案 B（Vite SPA）与 C（全 TypeScript 后端）被否决：A 与 PRD 零偏差，且 Manim / AI 生态在 Python 侧最顺；代价是 Scene DSL 类型需要在 TS 与 Python 两侧维护（见 §8）。

## 2. 整体架构

```mermaid
flowchart TB
  subgraph Browser
    WEB[apps/web · Next.js SPA<br/>工作台 / 画布 / 时间轴]
  end
  subgraph Node[Node 运行时]
    RENDER[apps/render · Remotion<br/>Scene 合成 → MP4]
    FFMPEG[FFmpeg]
  end
  subgraph Python[Python 运行时]
    API[apps/api · FastAPI<br/>业务服务 / AI 内容导演]
    WORKER[Celery Worker<br/>渲染任务 / Manim]
    MANIM[Manim CE]
  end
  subgraph Infra[本地基础设施 · Docker Compose]
    PG[(PostgreSQL 17)]
    REDIS[(Redis 8)]
    MINIO[(MinIO)]
  end
  PKG[/packages/<br/>scene-dsl · animation/]

  WEB -- HTTP/JSON --> API
  API --> PG & REDIS & MINIO
  API -- 入队 --> REDIS
  REDIS --> WORKER
  WORKER --> PG & MINIO
  WORKER -- CLI --> RENDER
  WORKER --> MANIM
  RENDER --> FFMPEG
  MANIM --> FFMPEG

  WEB -. 画布预览 .-> PKG
  RENDER -. 成片渲染 .-> PKG
```

**同源渲染原则的落地**：`packages/animation` 的 `SceneRenderer` 是 `time`（秒）的纯函数，不依赖 Next 或 Remotion。web 画布把本地时间轴的 `time` 传进去做预览；Remotion 合成把 `frame / fps` 传进去出成片。两者消费同一份 Scene DSL 和同一套组件实现。

## 3. 选型清单

| 层级 | 选型 | 版本基线（本机已验证） | 说明 |
|---|---|---|---|
| 运行时 | Node.js | 22.24.0（开发镜像 `node:22-bookworm-slim`） | `engines.node >= 22` |
| 包管理 | pnpm workspaces | 10.32.0 | 单仓多包；`workspace:*` 协议互引 |
| 语言 | TypeScript | 5.9 | `strict`，包以 TS 源码分发，由消费方转译 |
| 前端框架 | Next.js（App Router，SPA 模式） | 16.5.2 | `cacheComponents: false`；页面全部为 client component，不依赖 SSR/SSG |
| UI | React | 19.3.1 | 与 Remotion 4 兼容 |
| 样式 | Tailwind CSS | 4.3.3 | 通过 `@tailwindcss/turbopack` 接入 |
| 组件库 | shadcn/ui（`base-nova`，neutral） | CLI 4.x | `components.json` 已就位；组件按需 `shadcn add` |
| 流程图 | React Flow（`@xyflow/react`） | 13.1.0 | PRD：流程图、节点连接 |
| 公式 | KaTeX | 0.19.1 | 同步渲染、体积小，预览与成片一致 |
| DSL 校验 | zod | 4.6.7 | Scene DSL Schema 与 TS 类型单一来源 |
| 视频合成 | Remotion | 4.0.550 | 组合 `Scene`，`calculateMetadata` 从 DSL 推导尺寸/时长 |
| 数学动画 | Manim CE | 0.22.1 | 产物作为素材嵌入场景，不维护第二套动画实现 |
| 视频处理 | FFmpeg | 5.1.9（Debian bookworm，镜像内 apt） | 编码、混音、字幕烧录 |
| 矢量渲染依赖 | Cairo / Pango | 1.16 / 1.50（Debian bookworm，镜像内 apt） | Manim / pycairo 运行时依赖 |
| 后端语言 | Python | 3.12（uv 管理） | `apps/api/.python-version` |
| Python 工具链 | uv | 0.11.1（镜像 `ghcr.io/astral-sh/uv:0.11.1`） | 依赖与虚拟环境；`uv.lock` 锁定 |
| Web 框架 | FastAPI | 0.168.1 | Uvicorn 0.58 提供 ASGI |
| 配置 | pydantic-settings | 2.16.4 | 环境变量优先，其次 `.env` |
| ORM | SQLAlchemy 2（async）+ psycopg 3 | 2.1.10 / 3.3.10 | API 侧 async engine；Celery 任务内另建 sync engine |
| 迁移 | Alembic | 1.20.1 | 首个模型落地时初始化 `migrations/` |
| 任务队列 | Celery（Redis 作 broker + backend） | 5.7.0 | 长耗时渲染任务、重试、路由 |
| 缓存 / 队列 | Redis | 8（Docker 镜像 `redis:8`） | 任务状态与缓存 |
| 数据库 | PostgreSQL | 17（Docker 镜像 `postgres:17`） | 结构化数据 |
| 对象存储 | MinIO（S3 兼容） | Docker 镜像（digest pinned；可用 `MINIO_IMAGE` 覆盖） | 图片、音频、视频；生产切 S3。MinIO 已从 Docker Hub 撤下公开镜像，默认用国内缓存快照（仅 amd64，arm64 走模拟） |
| 开发环境 | Docker Compose | Compose v2 | 一个镜像覆盖 Node 22 + pnpm 10 + Python 3.12 + uv + FFmpeg + Cairo/Pango；源码 bind mount，依赖与数据用命名卷 |
| LLM 调用 | httpx → OpenAI 兼容接口（GLM） | 0.29.0 | 异步 HTTP；`LLM_API_KEY` 为空时自动回退到 Mock 导演；带图片的评审请求走 `LLM_VISION_MODEL`（缺省同主模型） |
| 配音 | edge-tts | ≥7.0 | 免费、中文自然、pip 直装、无需 key；后续可换付费 TTS |
| 后端质量 | ruff + pytest(+asyncio) | 0.17.7 / 9.2.0 | lint、format、测试 |
| 前端质量 | ESLint（`eslint-config-next`）+ `tsc` | ESLint 10 | `pnpm lint` / `pnpm typecheck` |

## 4. PRD 中开放选项的定论

| PRD 原文 | 定论 | 理由 |
|---|---|---|
| 任务队列：Celery / RQ | **Celery** | 渲染任务长耗时、需要重试/路由/结果后端；Celery 生态成熟，Redis 同时承担 broker 与 backend。 |
| AI 编排：LangGraph 或轻量工作流 | **第一、二阶段用轻量自研工作流**（pydantic 模型 + 显式步骤函数），第三阶段再评估 LangGraph | 策划→脚本→分镜→DSL 是线性多步流程，带 Schema 校验与最多 3 次修复重试即可；先不引入图编排抽象。 |
| 对象存储：MinIO / S3 | **本地 MinIO（Docker），生产 S3** | 同一 S3 API，代码不区分。 |
| 前端：Next.js | **保留 Next.js，但按 SPA 使用** | 工作台无 SEO/SSR 需求；关闭 `cacheComponents`/预取，页面全部 client component。 |
| 图形画布：SVG / Canvas | **SVG 优先**（`SceneRenderer` 输出 SVG） | 元素可寻址、易做选中/编辑、与 Remotion 渲染一致；大数据量热力图等再局部用 Canvas。 |
| 公式：KaTeX / MathJax | **KaTeX** | 同步渲染、无异步字体加载，视频帧确定性更好。 |

## 5. Monorepo 结构与依赖方向

```text
VideoMaker/
├── apps/
│   ├── web/        @videomaker/web     Next.js 创作工作台（:3000）
│   ├── api/        @videomaker/api     FastAPI 业务 + AI 服务（:8000），Celery worker 同目录
│   └── render/     @videomaker/render  Remotion 合成（CLI / Studio）
├── packages/
│   ├── scene-dsl/  @videomaker/scene-dsl  Scene DSL zod Schema + TS 类型（无 React 依赖）
│   └── animation/  @videomaker/animation  动画组件注册表 + SceneRenderer（仅依赖 React）
├── scripts/
│   └── services.sh                      Docker 服务管理（setup/start/stop/status/reset）
├── docs/
│   ├── PRD.md
│   └── tech-stack.md                    本文
├── Dockerfile / compose.yaml            开发镜像与本地服务编排
├── package.json / pnpm-workspace.yaml / pnpm-lock.yaml
└── README.md
```

依赖方向（只能单向）：

```text
apps/web ──► packages/animation ──► packages/scene-dsl
apps/render ┘
apps/api（Python，独立；通过 HTTP/JSON 与 web 交互，通过文件/CLI 与 render 交互）
```

规则：
1. `packages/*` 不得依赖 `apps/*`，`animation` 不得依赖 `remotion` 或 `next`。
2. 新增动画组件：在 `scene-dsl` 的 `ELEMENT_PROP_SCHEMAS` + `elementSchema` 登记 props Schema，在 `animation` 实现组件并用 `registerElement` 注册。
3. Python 侧解析 LLM 输出的 Scene DSL 时，必须做等价校验（见 §8）。

## 6. 本地环境（Docker Compose）

开发环境完全容器化，不依赖宿主机安装 Node / Python / FFmpeg / Cairo / Pango。

| 组件 | 来源 | 端口 / 凭据 | 管理方式 |
|---|---|---|---|
| Node 22 + pnpm 10 | 开发镜像（`Dockerfile`） | — | `scripts/services.sh exec pnpm ...` |
| Python 3.12 + uv | 开发镜像（`Dockerfile`） | — | `scripts/services.sh exec sh -c "cd apps/api && uv run ..."` |
| PostgreSQL 17 | `postgres:17-bookworm` | `localhost:5432`，用户 `videomaker` / 密码 `videomaker`，库 `videomaker` | 数据卷 `pgdata` |
| Redis 8 | `redis:8` | `localhost:6379` | 容器 |
| MinIO | `MINIO_IMAGE`（默认国内可达镜像缓存） | API `:9000`，控制台 `:9001`，`minioadmin / minioadmin` | 数据卷 `miniodata` |
| FFmpeg / Cairo / Pango | 开发镜像内 apt（FFmpeg 5.1.9） | — | 随镜像构建 |
| 字体 | 镜像内 apt（Inter / Noto CJK / Liberation）+ 入库的 `ops/fonts/STIXTwoMath-Regular.ttf` | — | STIX Two Math 来源与版本见 `ops/fonts/README.md`；视觉 baseline 绑定这套字体 |
| Remotion Chrome Headless Shell | `deps-browser` 服务预下载（`setup` 时装入 bind mount 的 `apps/render/node_modules/.remotion`，3 次尝试） | — | 下载失败不阻塞 api / web / worker；恢复后 `docker compose run --rm deps-browser` 补装 |

一键脚本：

```bash
scripts/services.sh setup    # 构建镜像并把 Node / Python / Chrome 依赖装进命名卷
scripts/services.sh start    # 启动 PG / Redis / MinIO / API / Web / Worker
scripts/services.sh status   # 查看容器与健康状态（解析 /api/health 的 status，degraded 不算就绪）
scripts/services.sh stop     # 停止容器（保留数据卷）
scripts/services.sh reset    # 删除当前项目的容器与数据卷（先确认项目名，--yes 跳过）
```

应用端口：web `:3000`，API `:8000`（Swagger：`http://localhost:8000/docs`），Remotion Studio `:3002`（`docker compose --profile studio up -d studio`）。compose 项目名默认取仓库目录名，端口全部可用环境变量覆盖（`WEB_PORT` / `API_PORT` / `POSTGRES_PORT` / `REDIS_PORT` / `MINIO_PORT` / `MINIO_CONSOLE_PORT` / `STUDIO_PORT`），多 worktree 并行互不串扰。

设计要点：

- 源码目录以 bind mount 挂到 `/app`，`uvicorn --reload` 与 `next dev` 直接热重载。`shell` / `exec` 每次会顺带快速重放 `deps-node` / `deps-python`（已装好时是幂等的秒级空跑），Chrome 的 `deps-browser` 不在这条路径上。
- `node_modules`、`apps/api/.venv`、`apps/web/.next` 用命名卷隔离，避免宿主机与 Linux 容器的原生二进制混用；首次由 `deps-node` / `deps-python` 服务安装。
- API 容器启动时自动执行 `uv run alembic upgrade head`；测试库 `videomaker_test` 由 `tests/conftest.py` 自动创建。
- `apps/api/.env` 只承载 LLM / TTS 等个人配置；PG / Redis / MinIO 的容器内地址由 compose 注入，宿主机访问统一走 `localhost` 映射端口。

## 7. 关键约定

- **时间单位**：Scene DSL 中所有时间字段统一为秒；fps 固定 30（`apps/render/src/SceneComposition.tsx` 的 `FPS`）。
- **DSL 版本**：`DSL_VERSION = "1.2"`，`dsl_version` 字段随 Schema 变更提升；解析时兼容历史 `1.0` / `1.1` 并归一化。
- **布局原型**：`layout` 由 LLM 选择原型并填写内容槽位；`packages/animation/src/layouts.ts` 与 `apps/api/app/services/layouts.py` 各自实现同一套几何。服务端在 `validate_scene()` 中物化 layout 并执行布局 lint，客户端在渲染 layout-only 场景时展开。原型：`hero_statement` / `curve_annotation` / `bar_comparison` / `pipeline` / `token_attention`。
- **语义化编辑**：`Shot.layout` 保存原始槽位，工作台「布局」页签可切换原型、调 `density`、编辑 slots；`Shot.locked_elements` 锁定元素，AI 修改时后端强制回填锁定元素及其动画。`Project.style_preset` 提供配色 / 字号缩放 / 动效强度。
- **设计令牌**：唯一事实来源 `packages/scene-dsl/tokens/design-tokens.json`，TS 经 `packages/scene-dsl/src/tokens.ts`、Python 经 `apps/api/app/core/tokens.py` 读取同一文件，LLM 目录 `catalog.token_reference()` 也由它生成。覆盖颜色（静态色 + 随 `style.palette` 切换的强调色）、字族 / 字阶 / 行高 / 字重、间距 / 圆角 / 描边宽度 / 安全区、缓动 / 时长刻度 / 错峰间隔。DSL 的颜色字段写令牌名或 `#RRGGBB`，`fontSize` 写字阶名或像素值；`SceneRenderer` 按 `scene.style` 解析令牌（`resolveTokens` → `resolveSceneTokens`）并注入每个组件与字幕层，换配色即时作用于全片；字号缩放与动效强度在物化时烙入几何与动画时间，靠 `apply_style_preset` 重新物化。
- **词级动画锚点**：动画可选 `at: "word:梯度"`（可带 `+0.3`），渲染前按 `narration_cues` 平移动画窗口。
- **渲染预打包**：`ensure_bundle()` 按源码指纹预构建 Remotion bundle 并在进程内复用，避免每个分镜重复 webpack；源码变化自动失效。
- **视觉自检回路**：`POST /api/shots/{id}/ai-refine` → `Director.refine_scene`：按场景时长的 35% / 70% / 末帧渲染静帧（`render_still`，复用同一 bundle，半尺寸 PNG；末帧若正有元素淡出则改取淡出开始前的一帧），多模态模型按评审清单输出 `{score, verdict, issues[]}`，问题转成逐条修改指令走 `edit` 修复通道，再复评。达标（默认 90 分）即停，只保留评分最高的版本，同分或降分保留原场景，未提分的轮次不保留、下一轮从最佳版本继续；锁定元素在复评前回填，冲突则拒绝该候选。
- **视觉回归**：`pnpm --filter @videomaker/render visual` 用 Remotion still + pixelmatch 对 13 个 golden scene（含两个令牌驱动的非默认配色场景）做 0.1% 像素阈值对比。
- **组件坐标系**：组件在自身局部坐标系以 `(0,0)` 为左上角绘制；位移、缩放（以中心为原点）、透明度由 `SceneRenderer` 根据 `ElementState` 统一施加。
- **校验失败反馈**：`parseScene` 返回 `[{ path, message }]`，可直接回传给 LLM 修复；Remotion 合成在 `calculateMetadata` 阶段校验，不合法即报具体字段错误。
- **配置**：`apps/api/.env.example` 为模板，实际 `.env` 已 gitignore。

## 8. 已知事项与后续

1. **Python 侧 DSL 校验**：已由 `apps/api/app/schemas/scene.py` 以 pydantic 镜像实现（结构 + 参数范围 + 交叉校验），与 zod Schema 手工同步；两侧任一修改必须同步另一侧（后续可考虑从 zod 导出 JSON Schema 自动生成）。
2. **Alembic**：`apps/api/migrations/`，`uv run alembic upgrade head` 应用。
3. **Remotion 接入后端**：Celery 任务 `videomaker.export_project` 逐分镜调用 Remotion CLI（`apps/render`，props 含 scene / audioSrc / subtitles），FFmpeg concat 拼接；分镜片段按内容哈希缓存在 `renders/shots/`，实现局部重渲。
4. **shadcn 在线初始化失败**：`shadcn init` 对 `ui.shadcn.com` 的请求在当前网络下超时，已手工落地等价配置（`components.json`、`src/lib/utils.ts`、`globals.css` 主题）。工作台 UI 目前是手写 Tailwind 组件；后续 `shadcn add <component>` 需要网络可达。
5. **ESLint peer 警告**：`eslint-config-next@16.5.2` 的 peer 声明未覆盖 ESLint 10（create-next-app 模板自带），仅警告，不影响 lint。
6. **Manim 上游警告**：`screeninfo 0.8.1` 在 Python 3.12 下有一条 `DeprecationWarning`，不影响渲染。Manim 已可运行，尚未接入场景管线（按 PRD 作为素材嵌入）。
7. **链式 move**：动画按 start 升序从当前状态插值，首尾相接的 move 可链式衔接；重叠动画以后开始者为准（近似）。
8. **公式渲染**：第一阶段 `formula` 使用 Unicode 数学符号文本；KaTeX 渲染待后续接入（需处理 SVG/foreignObject 与 Remotion 字体加载）。
9. **图片元素**：`image` 通过 SVG `<image>` 加载远程 URL，Remotion 不会自动等待图片加载完成，正式使用前需接入 `delayRender`。
10. **Mock 导演**：`LLM_API_KEY` 为空时自动切换为确定性 Mock（按分镜序号轮换 hero_statement / curve_annotation / bar_comparison / pipeline / token_attention 五个布局原型），用于开发与测试；界面与 API 响应中的 `llm_provider` 字段标明来源。
11. **Next 生成文件**：已在 `apps/web/next.config.ts` 关闭 `agentRules`，避免在子目录生成与根目录冲突的 `AGENTS.md`。
12. **数据模型简化**：第一阶段未建独立 Script 表（分镜直接挂在 Project 下），Asset / AudioTrack / Template 表待后续阶段。
13. **LLM 延迟与重试**：真实 GLM（glm-5.3-flash）单次场景生成约 45s，分镜生成并发 3 路；HTTP 超时 240s，超时 / 5xx / 429 带退避重试 2 次（`LLM_TIMEOUT`、`LLM_MAX_RETRIES` 可调）。真实测试中偶发首版 `ticks` 非整数，由修复重试自动纠正。
14. **渲染质量**：布局原型把坐标 / 字号 / 间距 / 注释落点收回到代码；文本使用真实字体度量（canvas measureText，SSR 回退估算）+ `textLength` 兜底；公式单行自动缩放；布局 lint 在 LLM 修复回路中检查安全区 / 重叠 / 文本溢出 / 字号 / 对比度。绝对坐标元素在渲染前由 `clampToSafeArea()` 推回安全区。
15. **JSON 列持久化**：SQLAlchemy 不跟踪 JSON 列的原地修改，所有对 `shot.scene` 的更新都通过整体重新赋值完成（见 `_sync_scene_duration` 及其回归测试）。
16. **视觉评审的边界**：评审只看得到静帧（默认 3 帧），听不到配音，判断的是版面与可读性，不是叙事质量；多模态打分有噪声，因此回路只在评分严格提高时采纳修改。评审模型需支持图片输入，主模型不支持时单独配置 `LLM_VISION_MODEL`。Mock 导演下评审是确定性的（首次 64 分、复评 91 分），用于无 key 跑通链路。
17. **视觉自检回路的耗时**：实测（glm-5.3-flash）单次评审或修改约 1.5~2 分钟，两轮含校验重试的整次请求约 14 分钟；接口目前是同步的，期间工作台不可操作，改成带进度的后台任务是后续方向。真实运行暴露的主要浪费是评审给出越出安全区的移动建议（如「整体下移 250px」，而 y 1480 以下是字幕区）导致修改反复校验失败，已在评审 / 编辑提示词中写明安全区数值，并让安全区 lint 报错带上允许范围。
18. **设计令牌基线的边界**：硬编码视觉值的拦截目前是 `packages/animation/src/tokens.test.ts` 的源码扫描，只覆盖进入成片的渲染代码（组件、字幕层、布局原型），编辑器选框等工作台 UI 颜色不在其内；第二阶段的组件契约 lint 再扩展到非纯函数、非确定性等检查。字阶与间距令牌原样收编了改造前手调的数值（如字阶 `label 30` / `body 32` / `callout 34`，标签偏移 10 / 12 / 14 / 16），以保证 golden 像素不变，收敛成更干净的刻度需要一次带视觉回归的调整。数据序列色板与多套风格令牌（PRD §7.2）留到后续阶段。
19. **默认动画时长已归一到刻度**：布局原型的默认动画时长统一取自动效令牌（0.2 / 0.4 / 0.6 / 1.8 / 2.8 秒），序列错峰间隔统一为 0.1 秒。原先手写的 0.3 / 0.5 / 0.65 / 0.7 / 0.8 秒窗口因此有不超过 0.2 秒的微调，各元素全部出现后的结束帧不变。
20. **镜头标题取值的两侧差异（既有，未在本次收口）**：`curve_annotation` / `bar_comparison` / `pipeline` / `token_attention` 的标题，TS 侧取 `layout.slots.title`，Python 物化取 `scene.title`（`hero_statement` 两侧都用场景标题）。设计令牌基线保持了两侧原有行为。
