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
| 公式 | KaTeX | 0.19.1 | 同步渲染、体积小，预览与成片一致；`formula` 元素写 LaTeX 源码 |
| DSL 校验 | zod | 4.6.7 | Scene DSL Schema 与 TS 类型单一来源 |
| 视频合成 | Remotion | 4.0.550 | 组合 `Scene`，`calculateMetadata` 从 DSL 推导尺寸/时长 |
| 数学动画 | Manim CE | 0.22.1 | 内置参数化模板渲染成片段，经 `video` 元素作为素材嵌入场景；不执行任意代码、不依赖 LaTeX |
| 视频处理 | FFmpeg | 5.1.9（Debian bookworm，镜像内 apt） | 编码、混音、字幕烧录、镜头间转场（xfade / acrossfade） |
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
- **DSL 版本**：`DSL_VERSION = "1.5"`，`dsl_version` 字段随 Schema 变更提升；解析时兼容历史 `1.0` ~ `1.4` 并归一化。
- **数据图表与图片标注**（DSL 1.5）：`line_chart` 自带坐标轴、等距的类目 x 轴、图例与多条 series（依次入场），y 轴范围、类目轴与图例折行的计算在纯模块 `packages/animation/src/scale.ts`（与坐标系统共用 `niceStep` / `tickValues`，按步长自身的精度取整刻度值），有 node:test 覆盖；`matrix` 的 `stack` / `shape` 把矩阵叠成张量；`image` 的 `annotations` 按 `image-fit.ts::imageContentBox` 算出的实际画面定位（`fit` + `aspectRatio`），可按 `at` 逐条出现，cover 模式裁剪到元素盒。交叉校验（各 series 个数一致、labels 个数一致、`yMin < yMax`）在 TS 侧是 zod refine、Python 侧在 `_validate_cross`，报错路径一致。
- **公式排版**：`formula` 的 LaTeX 源码由 KaTeX（`packages/animation` 依赖）排成 HTML，放在 SVG `foreignObject` 里；格式识别（`detectFormulaFormat`）与语法检查（`app/core/formula.py`）在 TS / Python 两侧等价。公式不折行，按真实排版宽度等比缩小，缩放比例由挂载后的测量得到——测量永远量未缩放的内容层，所以重复测量幂等。成片渲染在 KaTeX 字体就绪后才挂载渲染器（`delayRender`），画布预览与成片等同一组字体（`katex.min.css` 在 `apps/web` 与 `apps/render` 各自引入）。
- **布局原型**：`layout` 由 LLM 选择原型并填写内容槽位；`packages/animation/src/layouts.ts` 与 `apps/api/app/services/layouts.py` 各自实现同一套几何。服务端在 `validate_scene()` 中物化 layout 并执行布局 lint，客户端在渲染 layout-only 场景时展开。原型：`hero_statement` / `curve_annotation` / `bar_comparison` / `pipeline` / `token_attention`。
- **版本管理**：`SceneVersion` 为每次场景修改留一条版本（`source`、修改说明 `note`、当时的 `layout` 与场景），`GET /api/shots/{id}/versions` 列表、`POST .../versions/{v}/restore` 恢复；恢复会再记一条 `restore` 版本。工作台的自动保存提交全量字段，后端按场景内容比较，没变就不记版本；撤销 / 重做 / 跳转历史后的保存带 `history_action` / `history_label`（`useHistory` 的 `pendingNavigation`），记为 `history` 版本并写明「撤销：渲染片段」这类说明。工作台「历史」页签的上半部分是本次会话的操作历史（`history-state.ts` 的纯状态机，可跳到任意一步之后），下半部分是服务端版本快照。
- **语义化编辑**：`Shot.layout` 保存原始槽位，工作台「布局」页签可切换原型、调 `density`、编辑 slots；`Shot.locked_elements` 锁定元素，AI 修改时后端强制回填锁定元素及其动画。`Project.style_preset` 提供配色 / 字号缩放 / 动效强度。
- **设计令牌**：唯一事实来源 `packages/scene-dsl/tokens/design-tokens.json`，TS 经 `packages/scene-dsl/src/tokens.ts`、Python 经 `apps/api/app/core/tokens.py` 读取同一文件，LLM 目录 `catalog.token_reference()` 也由它生成。画幅也在这个文件里：顶层 `canvas` / `safeArea` / `zones` / `layouts` 是默认竖屏 9:16，`frames["16:9"]` 是横屏 16:9 的一整套，`createTokens(raw, style, canvas)` / `resolve_tokens(style, canvas)` 按画布尺寸匹配后叠加；布局原型与字幕层的几何只从 `tokens.layouts` 读。覆盖颜色（静态色 + 随 `style.palette` 切换的强调色）、字族 / 字阶 / 行高 / 字重、间距 / 圆角 / 描边宽度 / 安全区、缓动 / 时长刻度 / 错峰间隔。DSL 的颜色字段写令牌名或 `#RRGGBB`，`fontSize` 写字阶名或像素值；`SceneRenderer` 按 `scene.style` 解析令牌（`resolveTokens` → `resolveSceneTokens`）并注入每个组件与字幕层，换配色即时作用于全片；字号缩放与动效强度在物化时烙入几何与动画时间，靠 `apply_style_preset` 重新物化。
- **词级动画锚点**：动画可选 `at: "word:梯度"`（可带 `+0.3`），渲染前按 `narration_cues` 平移动画窗口。
- **渲染预打包**：`ensure_bundle()` 按源码指纹预构建 Remotion bundle 并在进程内复用，避免每个分镜重复 webpack；源码变化自动失效。bundle 的 `public/` 是构建时的快照，而旁白音频与媒体库对象是渲染前才安装的：`_run_remotion` 每次调用前用 `sync_static_assets` 把本次渲染用到的文件补进 bundle，否则 bundle 已存在时新装的文件 404。
- **视觉自检回路**：`POST /api/shots/{id}/ai-refine` → `Director.refine_scene`：按场景时长的 35% / 70% / 末帧渲染静帧（`render_still`，复用同一 bundle，半尺寸 PNG；末帧若正有元素淡出则改取淡出开始前的一帧），多模态模型按评审清单输出 `{score, verdict, issues[]}`，问题转成逐条修改指令走 `edit` 修复通道，再复评。达标（默认 90 分）即停，只保留评分最高的版本，同分或降分保留原场景，未提分的轮次不保留、下一轮从最佳版本继续；锁定元素在复评前回填，冲突则拒绝该候选。
- **视觉回归**：`pnpm --filter @videomaker/render visual` 用 Remotion still + pixelmatch 对 20 个 golden scene（含两个令牌驱动的非默认配色场景、一个长标题适配场景、一个 KaTeX 公式场景、一个视频层叠加场景、一个图片素材场景，以及折线图、图片标注与张量叠层各一个）做 0.1% 像素阈值对比。
- **策划与脚本**：策划存 `Project.plan`（JSON），形态由 `app/core/plan.py::normalize_plan` 统一保证——LLM 输出、用户编辑与旧策划读取都走它；`POST /api/projects/{id}/plan` 带 `section` 时只重新生成该部分（`task="plan_section"`）。镜头的转场以 `Shot.transition` 为准，生成分镜与保存分镜时写入 `scene.transition`（时长沿用场景已有值，没有则取默认 0.4~0.5 秒）。转场在导出拼接时合成：`concat_videos` 按 `app/core/transitions.py` 生成的 xfade / acrossfade 滤镜图把相邻两镜叠化（每条链路末尾用 `fps` 统一帧率与时间基——xfade 要求输入帧率是确定的常数，`setpts` 之后帧率会被清掉），片段本身不带转场，所以改转场不必重渲；预览用 `packages/animation` 的 `SceneEntrance` 演入场半程，方向与 xfade 的实际方向一致。
- **内容输入与创作要求**：`Project` 带 `source_kind` / `source_content`（用户最初的输入）与 `brief`（创作要求，JSON 内含各字段来源 `origins`），迁移 `c9d0e2f4a6b8`；主题与受众同步到各自的列。提取走 `Director.extract_brief`（`task="brief"`，不落库），规范化只有 `app/core/brief.py::normalize_brief` 一处：显式字段覆盖推断结果并记为 `explicit`，其余记为 `inferred`。`SUPPORTED_RATIOS` 目前只有 9:16，16:9 在横屏接上前返回 400。已有脚本由 `Director.import_script`（`task="script_import"`）整理成分镜，忠实于原文；策划弹窗里的创作要求编辑与策划在同一次 `PATCH` 里保存。
- **分镜的结构操作**：复制 / 拆分 / 合并都保留第一个镜头所在的行（场景、布局、版本历史不丢），其余段是紧跟其后的新镜头；合并只接受相邻的镜头。拆分由前端 `apps/web/src/lib/shots.ts` 切句归段、服务端 `split_shot` 校验「各段拼接等于原旁白」。`regenerate_shot` 与批量生成分镜共用 `_scene_payload` / `_store_generated_scene`，只写目标分镜，失败时保留上一版并返回 422。增删分镜后经 `_reload_project`（`populate_existing`）重载集合，保证接口按 `order_index` 返回。
- **素材库**：项目级 `Asset`（`Project 1:N Asset`）保存对象 key、种类、尺寸、时长与缩略图 key，对象存 MinIO（`assets/<项目 id>/<随机串>_<文件名>`，不可变），场景通过 `media://<key>` 引用，复用既有的预览 / 导出媒体链路。上传经扩展名分类、文件头签名核对（`app/core/assets.py::sniff_signature`）与流式大小上限（图片 15 MB / 视频 200 MB / 音频 30 MB）三道校验，ffprobe 读元数据、ffmpeg 生成 480 宽的 JPEG 缩略图（都失败不阻断上传）；仍被场景引用的素材不能删除（409）。前端上传走 XHR（`api.uploadAsset`）以拿到进度，插入画布的几何是 `apps/web/src/lib/assets.ts` 里的纯函数（node:test 覆盖）。
- **多轨时间轴**：`apps/web/src/components/workbench/timeline.tsx` 只读展示场景 / 动画 / 旁白 / 字幕 / 音乐轨道与播放头；刻度间隔、时间 ↔ 位置、动画条分行（`packRows`：首尾相接算不重叠）与旁白词级时间戳合并（`groupCues`）在 `apps/web/src/lib/timeline.ts`，node:test 覆盖。擦洗用显式的指针事件（按下即定位，不依赖各浏览器对原生滑块的点击行为），另有一个只给键盘与读屏用的透明滑块。
- **编辑器几何**：画布缩放与元素缩放的几何都是纯函数并有 node:test 覆盖——`apps/web/src/lib/zoom.ts`（档位、滚轮缩放、适应窗口的倍率、缩放锚点）与 `packages/animation/src/edit.ts`（`resizeFromCorner` / `resizeElement` / `translateElement`）。`SceneRenderer` 只在宿主传入 `onElementResizeEnd` 时画角柄，过程中按实时盒子本地渲染，松手才交给宿主写回（一次缩放 = 一条撤销记录）；服务端保存时仍会把元素钳回安全区。叠放顺序就是 `scene.elements` 的数组顺序（`apps/web/src/lib/elements.ts::reorderElement`）。
- **组件坐标系**：组件在自身局部坐标系以 `(0,0)` 为左上角绘制；位移、缩放（以中心为原点）、透明度由 `SceneRenderer` 根据 `ElementState` 统一施加。
- **校验失败反馈**：`parseScene` 返回 `[{ path, message }]`，可直接回传给 LLM 修复；Remotion 合成在 `calculateMetadata` 阶段校验，不合法即报具体字段错误。
- **配置**：`apps/api/.env.example` 为模板，实际 `.env` 已 gitignore。

## 8. 已知事项与后续

1. **Python 侧 DSL 校验**：已由 `apps/api/app/schemas/scene.py` 以 pydantic 镜像实现（结构 + 参数范围 + 交叉校验），与 zod Schema 手工同步；两侧任一修改必须同步另一侧（后续可考虑从 zod 导出 JSON Schema 自动生成）。
2. **Alembic**：`apps/api/migrations/`，`uv run alembic upgrade head` 应用。
3. **Remotion 接入后端**：Celery 任务 `videomaker.export_project` 逐分镜调用 Remotion CLI（`apps/render`，props 含 scene / audioSrc / subtitles），FFmpeg concat 拼接；分镜片段按内容哈希缓存在 `renders/shots/`，实现局部重渲。
4. **shadcn 在线初始化失败**：`shadcn init` 对 `ui.shadcn.com` 的请求在当前网络下超时，已手工落地等价配置（`components.json`、`src/lib/utils.ts`、`globals.css` 主题）。工作台 UI 目前是手写 Tailwind 组件；后续 `shadcn add <component>` 需要网络可达。
5. **ESLint peer 警告**：`eslint-config-next@16.5.2` 的 peer 声明未覆盖 ESLint 10（create-next-app 模板自带），仅警告，不影响 lint。
6. **Manim 上游警告**：`screeninfo 0.8.1` 在 Python 3.12 下有一条 `DeprecationWarning`，不影响渲染。
   **Manim 作为素材源**（PRD 第一阶段「Manim 接入」）：场景通过 `video` 元素的 `manim: {template, params}` 引用内置模板（`apps/api/manim_templates/`，每个文件一个 `Template` 场景，参数经环境变量 `VM_PARAMS` / `VM_COLORS` 传入）。`app/services/manim.py` 只执行仓库内的参数化模板——LLM 与用户只填参数，不能提交任意代码；渲染在独立进程组里运行（`start_new_session`，超时整组 `SIGKILL`，带 `RLIMIT_CPU`），产物按内容哈希缓存到 MinIO（`manim/<模板>/<hash>.mp4`），哈希由模板源码、规范化参数、时长、质量与配色决定。`prepare_scene_media` 在每条落库路径（分镜生成、保存、AI 修改、视觉自检）前回填 `src`；单个片段失败只写 `dsl_errors`（元素保持原样，渲染成占位面板），不阻塞分镜。模板只用 Pango `Text` 排版、不依赖 LaTeX（Manim 自带的刻度数字与 `DecimalNumber` 走 LaTeX，模板里一律关掉）。
7. **链式 move**：动画按 start 升序从当前状态插值，首尾相接的 move 可链式衔接；重叠动画以后开始者为准（近似）。
8. **公式渲染**：`formula` 使用 KaTeX 排版 LaTeX（PRD 第一阶段的「出版级公式排版」）；不带 LaTeX 特征的历史 Unicode 公式仍走纯文本路径，`tokens` 的 `font.math` 字体栈只用于后者。
9. **图片与视频元素**：`image` 通过 SVG `<image>` 加载 `media://` 引用或远程 URL；Remotion 不会自动等待 SVG 图片，`SceneComposition` 在渲染器挂载前先加载并解码场景里的图片（`delayRender`），挂载后再等 `<image>` 逐个报 load 才放行截图（10 秒兜底：个别图片取不到也照常出片），否则素材库的图片在成片里可能截到空白。`video` 不画在 SVG 里（Remotion 不支持原生 `<video>` 的确定性逐帧）。`SceneRenderer` 把视频交给宿主注入的 `videoRenderer`，画在 SVG 下方的视频层，位置由 `video.ts` 的 `videoOverlayBox` 换算（与 SVG 元素的 `translate(cx cy) scale(s) translate(-w/2 -h/2)` 对应）；SVG 在该模式下是定位元素，否则会被绝对定位的视频层盖住。画布预览用 `HtmlVideo`（跟随场景时间轴播放 / 暂停），成片用 `OffthreadVideo`。渲染器只在时间轴 Provider 之下的 `VideoLayer` 里调用——`HtmlVideo` 通过 `VideoTimeContext`（`{time, playing}`）读场景时间，宿主（`ScenePlayer`）需要传 `playing`；时间轴停住时视频精确停在对应帧，播放时自己走、偏差超过 0.12s 才校正。`media://key` 在预览解析到 `/api/media/{key}`，在成片解析到 `staticFile("media/<mediaFileName(key)>")`——导出任务 `install_media_for_render` 负责把对象放到那里。
10. **Mock 导演**：`LLM_API_KEY` 为空时自动切换为确定性 Mock（按分镜序号轮换 hero_statement / curve_annotation / bar_comparison / pipeline / token_attention 五个布局原型），用于开发与测试；界面与 API 响应中的 `llm_provider` 字段标明来源。
11. **Next 生成文件**：已在 `apps/web/next.config.ts` 关闭 `agentRules`，避免在子目录生成与根目录冲突的 `AGENTS.md`。
12. **数据模型简化**：第一阶段未建独立 Script 表（分镜直接挂在 Project 下），AudioTrack / Template 表待后续阶段；素材表 `Asset` 已随素材库落地（迁移 `a6b8c0d2e4f6`）。脚本同样没有独立表，脚本字段直接在 `Shot` 上（`narration` / `visual` / `key_message` / `transition` / `components` / `duration`，迁移 `b7c9d1e3f5a7`）。创作要求与用户最初的输入直接在 `Project` 上（`brief` / `source_kind` / `source_content`，迁移 `c9d0e2f4a6b8`）。Project 的 `duration` 是全部分镜时长之和的冗余列，由 `refresh_project_duration`（SQL 聚合 + 显式刷新会话对象）在每条改变分镜时长的路径上同步；`cover_key` 在导出成功后由成片首帧生成。
13. **LLM 延迟与重试**：真实 GLM（glm-5.3-flash）单次场景生成约 45s，分镜生成并发 3 路；HTTP 超时 240s，超时 / 5xx / 429 带退避重试 2 次（`LLM_TIMEOUT`、`LLM_MAX_RETRIES` 可调）。真实测试中偶发首版 `ticks` 非整数，由修复重试自动纠正。
14. **渲染质量**：布局原型把坐标 / 字号 / 间距 / 注释落点收回到代码；文本使用真实字体度量（canvas measureText，SSR 回退估算）+ `textLength` 兜底；公式单行自动缩放；布局 lint 在 LLM 修复回路中检查安全区 / 重叠 / 文本溢出 / 字号 / 对比度。绝对坐标元素在渲染前由 `clampToSafeArea()` 推回安全区。
15. **JSON 列持久化**：SQLAlchemy 不跟踪 JSON 列的原地修改，所有对 `shot.scene` 的更新都通过整体重新赋值完成（见 `_sync_scene_duration` 及其回归测试）。
16. **视觉评审的边界**：评审只看得到静帧（默认 3 帧），听不到配音，判断的是版面与可读性，不是叙事质量；多模态打分有噪声，因此回路只在评分严格提高时采纳修改。评审模型需支持图片输入，主模型不支持时单独配置 `LLM_VISION_MODEL`。Mock 导演下评审是确定性的（首次 64 分、复评 91 分），用于无 key 跑通链路。
17. **视觉自检回路的耗时**：实测（glm-5.3-flash）单次评审或修改约 1.5~2 分钟，两轮含校验重试的整次请求约 14 分钟；接口目前是同步的，期间工作台不可操作，改成带进度的后台任务是后续方向。真实运行暴露的主要浪费是评审给出越出安全区的移动建议（如「整体下移 250px」，而 y 1480 以下是字幕区）导致修改反复校验失败，已在评审 / 编辑提示词中写明安全区数值，并让安全区 lint 报错带上允许范围。
18. **设计令牌基线的边界**：硬编码视觉值的拦截目前是 `packages/animation/src/tokens.test.ts` 的源码扫描，只覆盖进入成片的渲染代码（组件、字幕层、布局原型），编辑器选框等工作台 UI 颜色不在其内；第二阶段的组件契约 lint 再扩展到非纯函数、非确定性等检查。字阶与间距令牌原样收编了改造前手调的数值（如字阶 `label 30` / `body 32` / `callout 34`，标签偏移 10 / 12 / 14 / 16），以保证 golden 像素不变，收敛成更干净的刻度需要一次带视觉回归的调整。数据序列色板与多套风格令牌（PRD §7.2）留到后续阶段。
19. **默认动画时长已归一到刻度**：布局原型的默认动画时长统一取自动效令牌（0.2 / 0.4 / 0.6 / 1.8 / 2.8 秒），序列错峰间隔统一为 0.1 秒。原先手写的 0.3 / 0.5 / 0.65 / 0.7 / 0.8 秒窗口因此有不超过 0.2 秒的微调，各元素全部出现后的结束帧不变。
20. **镜头标题取值两侧一致**：`curve_annotation` / `bar_comparison` / `pipeline` / `token_attention` 的标题两侧都取 `layout.slots.title`，`hero_statement` 两侧都用场景标题（`tests/unit/test_layouts.py::test_layout_title_comes_from_slot_except_hero` 守护；此前 Python 侧五个原型都用场景标题，成片与 golden 的标题对不上）。
21. **横屏 16:9（PRD §5.8.1）**：画幅随画布走，不做两套渲染。令牌里登记画幅（见「设计令牌」），服务端在物化、lint 与安全区钳制时按场景画布取几何，`Director.scene(canvas=...)` 带项目画布并把 `catalog.frame_guide(canvas)` 放进 payload（提示词不再写死竖屏坐标）。输出比例决定全片画布：创作要求里的 `aspect_ratio` 写进 `Project.settings`，已有生成好的场景后不能再改。横屏的 pipeline 从左到右排（`direction: "right"`，节点 480×150）、token 一行排开（`columns: [1..8]`）、Manim 片段在左、公式与说明在右侧、字幕贴近底边。token 整排连同焦点描边要落在安全区内：chip 的可用宽度取「轨道宽度」与「安全区内去掉两侧描边」的较小者，竖屏数值不变。横屏 golden：`landscape_hero` / `landscape_curve` / `landscape_pipeline` / `landscape_tokens` / `landscape_video`，竖屏字幕层由 `subtitle_portrait` 钉住。
22. **canvas 文本度量不认 `medium` 字重**：`ctx.font = "medium 40px …"` 在 Chrome 里整条赋值被拒绝、沿用上一次设置成功的字体——预览里按 10px 量（该换行的不换），成片里按上一个元素的字号量（竖屏字幕被切成三行）。字重统一写成数字（`canvasFontSpec`，`text-metrics.ts`）。同时流程图节点的字号改为整张图统一、按「最长的一行」算：横屏节点较窄时，带公式说明的节点不再比别的节点小一号；竖屏的取值不变（golden 像素一致）。
23. **渲染静态资源的两处「存在即跳过」**：e2e 的 AI 优化回路渲染静帧前会把场景引用的媒体装进 Remotion 的 `public/media`，假的 Manim 片段（16 字节）因此留在了真实目录里；`install_media_for_render` 与 `sync_static_assets` 又都只看「文件存在」，坏文件被原样带进 bundle，真实导出报 `moov atom not found`（同一机制也会让重新配音后的导出仍用旧配音）。现在安装媒体时按对象大小核对、同步 bundle 时按大小 + 修改时间核对，测试里渲染落盘目录全部指向临时目录。

24. **配音的语速与风格预设（PRD §5.7.1）**：`VOICE_STYLES` 四种风格（专业技术讲解 / 自然口语 / 教学讲解 / 短视频节奏）各带音色、语速与音量 / 音调；`resolve_speech` 按显式参数 > 风格预设 > 分镜上次配音 > 系统缺省解析（显式选风格则整套生效，音色 / 语速可单独覆盖）。取值落 `Shot.voice_style` / `voice_rate`（迁移 `d6f0a2c4e8b9`），音频缓存键包含全部发声参数。工作台在分镜页签选风格 / 音色 / 语速并逐镜配音；项目级「AI 配音」不传参数时各镜沿用自己的上次取值。
25. **字幕样式（PRD §5.7.2）**：项目级 `Project.subtitle_style`（迁移 `e7a1b3d5f9c2`），字段全可选、缺省与不传完全一致（`subtitle_portrait` golden 保证不变）。渲染侧 `SubtitleLayer` 按 style 解析位置（底部带 / 安全区上缘）、字族（新增令牌 `font.serif`）、颜色、字号、描边（SVG `paint-order: stroke`）、关键词高亮（`highlightSegments` 把命中词切成染色 tspan，整行按真实度量排版后居中）与入场动画（淡入 / 升起，时长取动效令牌）。工作台在字幕页签编辑：颜色输入失焦提交，单字段 patch 由工作台排队合并到服务器最新值（避免连续快速修改互相覆盖）；「恢复默认」存空对象。导出 props 带 `subtitleStyle` 且进内容哈希。
26. **背景音乐（PRD §5.7.3）**：项目级 `Project.music`（迁移 `f3b2d4e6a8c1`），复用素材存储（`media://` 引用剥成裸 key）。混音在导出拼接完成后的独立步：`core/music.py` 的 `mix_plan` 按成片实际时长（probe）与素材时长算循环次数、裁剪段与淡入淡出包络（淡入淡出重叠时各砍一半），`afade_filter` 生成滤镜链，`render.mix_music` 以 `-c:v copy` 只重编码音频（`amix normalize=0` 不压低配音）。预览在 `ScenePlayer` 叠 `<audio>`：音量按 `lib/music.ts::musicVolumeAt`（与 afade 同公式）逐帧计算，播放位置偏差超 0.3 秒才校正（裁剪段取模循环）。时间轴音乐轨点亮并可点击打开设置弹窗；被引用素材删除返回 409，复制项目改写 BGM key。
27. **内容模板系统（PRD §6）**：七种内置模板在 `core/templates.py::CONTENT_TEMPLATES`（大纲骨架 + Hook + 提示），`template_reference()` 生成给提示词的目录。项目选模板存 `Project.template_key`（迁移 `a4c6e8f0b2d4`，含自定义模板表 `content_templates`）；`generate_plan` 经 `resolve_template` 把模板说明放进导演 payload（`payload.template`），PLAN_REQUIREMENTS 要求 outline 按结构组织、hook 按 Hook 类型设计。用户可把项目的 outline 另存为自定义模板（`save_project_template`，结构取 outline 段落名、hook 取策划 hook），`/api/templates` 提供列表 / 创建 / 删除；复制项目带 template_key。Mock 导演按 payload.template.structure 生成 outline（测试据此断言模板生效）。叙事节拍模板（谜题型 / 推导型 / 对比型）按 PRD 排期属第二阶段。
28. **导出前检查与单镜渲染（PRD §5.8.2 / §5.8.4）**：检查是纯逻辑 `core/export_checks.py`（error = 导出一定出问题，warning = 质量风险；逐镜快照 `ShotSnapshot.from_shot` 组装），运动突变与音画不同步依赖逐帧分析属第二阶段。单镜渲染 `POST /api/shots/{id}/render` 同步执行（Remotion 单镜几秒到几十秒），产物 `renders/shots/{shot_id}-{digest}.mp4` 按内容哈希（scene + subtitles + 配音 + 管线版本）缓存——场景没变不重复渲染（§5.8.3），`GET /api/shots/{id}/clip` 用 FileResponse 流出。测试不真跑渲染：只测校验分支，渲染成功路径由 acceptance 验收。
29. **发布辅助（PRD §5.8.5）**：`core/publish.py` 平台规格与极限词表；`POST /{id}/cover` 从最后一次成片任意帧生成封面（`Project.cover_key`，标题叠加 drawtext + `find_cjk_font()` 探测，失败降级不加标题）；`POST /{id}/publish-copy` 用 `Director.publish_copy` 生成标题 / 正文 / 话题标签（`Project.publish_copy`，迁移 `b8d2f4a6c0e8`，PATCH 编辑，极限词进 warnings 只提醒）；`GET /{id}/publish-spec?platform=` 按平台校验成片（成片不在本地时从对象存储取回再 probe）。工作台左栏「发布」页签聚合三项。系统不自动发布。
30. **安全区预设（PRD §7.3）**：预览参考线的平台遮挡参考（抖音 / 视频号 / 哔哩哔哩 + 自定义），`web/src/lib/safe-areas.ts::SAFE_AREA_PRESETS` 竖屏与横屏各一组比例；自定义可覆盖预设字段、钳 0~1 并保证 top < bottom（最小间距 0.2，测试覆盖浮点容差）。存工作区设置（sessionStorage），`guideRect` 按画幅取对应比例供 `SafeAreaGuides` 画遮挡阴影与虚线安全框；参考线不进成片、不影响渲染与 lint。
31. **质量指标（PRD §12）**：`metric_events` 表（迁移 `c0e2a4b6d8f0`）+ `services/metrics.py`。埋点在业务成功落库后记录：plan / script / storyboard / scene（value = 修复尝试次数，DSL 一次通过率）/ tts / export（value = 成片时长）/ ai_edit；聚合 `collect` 出创作完成率、DSL 一次通过率、重新生成率（版本历史多于一个的分镜占比）、布局原型复用率（带原始 layout 的分镜占比）与事件计数，`GET /api/metrics` 只读输出。UI 展示与平台表现数据（完播率等外部数据）留后续阶段。
32. **技术内容审核（PRD §5.2.5，第二阶段）**：生成分镜场景之前对脚本做一次 LLM 技术检查。纯逻辑 `core/review.py::normalize_review` 规范化 LLM 输出（level 白名单之外降为 warning、空 message 丢弃、shot_index 越界归 None、长文本截断），分级语义：error 阻塞生成 / warning 提示复核 / suggestion 不影响。门禁在 `generate_storyboard`：首次生成前跑 `Director.review_script`（`task="review"`，`REVIEW_SYSTEM` 按 PRD 七个检查点出题），有 error 且未带 `confirmReviewErrors` 时抛 `ReviewBlockedError` → 409 结构化问题清单（`ReviewIssueOut` 用 camelCase 字段名）；regenerate 不重跑审核。`POST /{id}/review` 手动审核即时计算不落库（与导出前检查同口径）。前端 header「内容审核」按钮与生成被 409 阻塞时的弹窗共用 `review-dialog`（error / warning / suggestion 三档 Alert 分开呈现，每条带镜头定位、原文摘录与修改建议）。Mock 审核（`_mock_review`）按内容确定性探测：旁白 / 画面描述含「100%」「百分百」→ error（无依据性能结论）、「绝对」「必然」→ warning（绝对化表达），恒定一条 suggestion——集成测试靠改旁白内容驱动门禁的三条路径（阻塞 / 确认放行 / regenerate 跳过）。
33. **运动基元进 DSL（PRD §5.3.8，DSL 1.6）**：`track` / `morph` / `camera` 三个基元进入 Scene DSL 与渲染层（schema 两侧同步，`ANIMATION_TYPES` / `_validate_cross` / `animationSchema` superRefine）。求值刻意不走 `resolveElementState` 的单元素模型——`packages/animation/src/motion.ts` 在渲染前把 track / morph 的结果逐帧合并进元素 props（组件实现零改动、无感知），camera 单独算出 SVG viewBox 并把视窗传给 `videoOverlayBox`（视频层与 SVG 同一变换）；字幕层经 `cameraSubtitleTransform` 贴住视窗相对位置、不随镜头缩放。多段 camera 与多个 move 一样链式衔接；morph 的文本无法渐进变形（KaTeX / 文本重排），在进度中点切换、几何连续插值。`motion.ts` 是被 node:test 直载的纯模块，相对导入带 `.ts` 扩展名（Node 不推断扩展名；`apps/render` tsconfig 因此启用 `allowImportingTsExtensions`，Remotion webpack 对显式扩展名按精确文件解析、bundle 验证通过）。golden `motion_track`（一步驱动文本 + 圆点）、`motion_morph`（几何插值 + toElement 替代）、`motion_camera`（视窗半程）钉住逐帧几何，27 个既有 golden 0.000% 不变。
34. **feature_map 组件（PRD §5.3.3~5.3.4，第二阶段）**：专业算法组件的第一个——0~1 二维网格按值深浅着色（强调色随项目配色），一个组件同时表达 Feature Map、Attention 权重矩阵、IoU / 置信度矩阵；`focus` 高亮窗口就是卷积核位置，track 经点路径 `focus.row` / `focus.col` 驱动即得「卷积核在输入上滑动」的连续动画（`applyMotionOverrides` 的 patch 键按 `.` 展开成嵌套对象，未触碰属性保持引用）。登记按 AGENTS.md 元素组件清单全链走：`ELEMENT_PROP_SCHEMAS` + `elementSchema` + builtins 注册 + Python `FeatureMapProps` + `ELEMENT_CATALOG` + 提示词元素清单 + 两侧布局 lint 的容器类型集合。校验：每行等长、focus 窗口不出界、值 0~1；`showValues` 只在格子够大时显示数值。golden `feature_map`（5×5 输入 + 2×2 输出 + 窗口）钉住渲染。
35. **code 组件（PRD §5.3.6，第二阶段）**：代码执行过程——等宽字体（新增令牌 `font.mono`，两侧读取同一 JSON 自动跟随）逐行渲染 + 行号 + 当前行执行高亮；`props.line`（1-based，0 = 无高亮）由 track 驱动即为逐行执行的动画，同一 track 同帧驱动旁边 text 元素显示变量状态（golden `code_walkthrough`：line 步进与状态文本同源）。未执行到的行淡显（视觉焦点跟 line 走），行数超容器时字号缩到 cellMin 下限；校验 line ≤ 代码行数（TS superRefine + Python `_validate_cross`），登记走元素组件全链（schema / builtins / Python props / catalog / 提示词清单 / 布局 lint 容器集合）。
36. **组件契约 lint + 登记脚手架（PRD §5.4 收获管线，第二阶段）**：新增组件的登记点从「AGENTS.md 的清单」升级为可执行的守护——`scripts/component-registry.mjs` 的 `auditRegistry` 逐类型检查全部登记点（schema props Schema 与联合分支、builtins 注册、Python `ELEMENT_PROP_MODELS`、`ELEMENT_CATALOG`、提示词「可用元素类型」清单跨行窗口、布局 lint 三类集合），`packages/animation/src/registry-audit.test.ts` 让遗漏在测试里变红；`scripts/scaffold-component.mjs <name> [说明]` 幂等地生成全部登记骨架（组件占位文件 + 各插入点，`before` 前插避免插进块内部）。审计顺带修了三处真实缺口：text/formula 的文字类型集合从 overlap 特判提取为命名集合（`_TEXT_TYPES` / `TEXT_TYPES`，两侧对称）、`video` 不在提示词元素清单（LLM 的 components 字段从不会建议视频片段）。这是收获管线的「契约检查 + 自动登记」两步；「生成组件代码 → golden 渲染 → 人工评审」在后续功能点接入同一管线。
37. **场景动画模板与组合优先检索（PRD §5.4，第二阶段）**：导演为镜头选表达方式的决策顺序落地为——命中场景模板就套用（payload.template_hint + SCENE_RULES 套用指引）、否则组件 / 原型组合生成、最后 escape hatch。内置两个模板：`gradient_descent_curve`（一维抛物线损失曲面 + 迭代轨迹 + track 驱动步数字幕，PRD 阶段二验收「梯度下降演示」的版式层）与 `normal_distribution_curve`（正态密度曲线 + 均值方差标注 + 公式）；都用 curve_annotation 原型承载，几何随画幅。检索是纯逻辑 `match_template`（关键词计分，≥2 命中提示；components 点名 video/manim 时不套——更具体的表达优先）。Mock 导演命中 hint 时直接调 build（与真实 LLM 同源），模板骨架可被 `validate_scene` 直接校验（layout 物化 + 动画 target 对齐）。曲线上的点沿曲线运动需要布局原型的动画槽位（物化像素坐标在模板 build 时未知），是后续增强点。

    gradient_descent_curve 已升级为阶段二验收版式：track 同步注解 θ 值（轨迹线性近似）与步数字幕两个 track，camera 按画布比例推近曲线主体区域再拉回全景（视窗不需要物化像素）；golden `gradient_descent_full` 固化 build 产物，真实渲染由单镜渲染实证（中段帧 θ 值推进 + 视窗推近，结尾帧拉回全景、θ = -0.00、第 8/8 步）。
38. **复杂动画的局部编辑（PRD §12 第二阶段·工作台）**：场景级运动基元（camera / track / morph）不属于单个元素，元素页签的动画 JSON 看不到它们——`motion-editor.tsx` 在元素页签的动画 JSON 区下挂「场景动画·结构化编辑」折叠块：按类型给表单（camera 的视窗四值、morph 的目标元素、track 的参数起点终点 + driven 逐项的元素/属性/文本模板或数值区间），删除动画也在面板里。改动走 `mutateScene` 的 zod 校验通道（非法值被拦截不落库），与 AI 修改、撤销重做同一数据路径。
39. **叙事留白（PRD §5.7.4，第二阶段）**：配音尊重内容模板声明的静默节拍——`CONTENT_TEMPLATES` 每个模板带 `lead_in / outro`（钩子型开场留白最长 0.8s，推导型 0.6s，结尾 0.5~0.8s）。`silence_for_shot` 只给第一镜发 lead、末镜发 outro；`synthesize_shot` 用 ffmpeg `adelay + apad` 补进音频并返回补完后的时长（`apply_silence`，lead/tail 进缓存键），词级时间戳 `WordCue.offset(lead)` 整体平移——场景动画的 `at:"word:…"` 锚点、字幕时间轴都仍然对齐真实语音。conftest 的 autouse `fake_silence_pad` 让任何测试不真跑 FFmpeg（假实现按节拍直接报告加长后的时长），真实滤镜链由真实配音实证：lead_in 0.8s 的项目第一镜音频时长精确 +0.8、首词 cue 从 0.1 平移到 0.9。
40. **导出的并行渲染（PRD §12 第二阶段·渲染性能）**：导出任务把「需要真正渲染」的片段（缓存未命中的）按 `render_parallel`（默认 2）有界并行——Remotion 每镜一个进程（`asyncio.to_thread` + Semaphore），进程内部仍有 `render_concurrency` 路分片；bundle 静态资源同步按文件 key 落盘（不同镜不同名），并行写没有冲突；AsyncSession 不进线程，进度在 await 点回事件循环后按完成数汇报。缓存命中的镜头不占并行额度。真实导出实证：六镜全量渲染从串行 ~45s 降到 28.3s 总（含拼接），成片 1080×1920、60.4s 完整。
41. **LLM 流式响应与并发上限（第二阶段·稳定性）**：验收演练暴露两个真实问题——storyboard 三路并发生成在账户限流的供应商上触发 429；大响应（Scene DSL 全文）在非流式请求下等不到任何字节就 ReadTimeout。对策：`complete_json` 改走 `stream=true`（`_post_stream`），httpx 的 read 超时只约束数据块间隔，持续输出就不会超时；并发由 `llm_concurrency`（默认 1）统一限制；429 用 15/30/60 秒的长退避序列。SSE 拼接是纯函数 `stream_content_lines`（单测覆盖 delta 拼接、[DONE] 终止、坏行忽略）。
42. **论文解析用 Docling（PRD 第三阶段）**：`POST /api/papers/extract` 上传论文 PDF → Docling（布局模型还原双栏阅读顺序、表格转 Markdown）→ 清洗限长（`core/paper.py`：跨行连词修复、20k 字符截断）→ 导演 brief 任务 kind="paper" 提取核心技术点进创作简报（BRIEF_SYSTEM 要求 topic 聚焦核心贡献、focus_points 按章节脉络）。解析不自己造轮子——pypdf 按对象顺序抽文本会把双栏论文左右栏交叉混排，喂给 LLM 的质量不可用；Docling 的布局模型是为此而生的。Docling 依赖 torch，函数内懒加载 + conftest 假实现（`fake_paper_parse`）保证测试不下载模型不推理；真实解析实测：95 页 Bottou 优化综述上传后 45s 内提取 14 万字符正文，真实 LLM 提取的核心技术点按章节脉络覆盖（独特性 / 主导原因 / 收敛理论 / 降噪路线 / 二阶方法）。
43. **叙事节拍模板（PRD 第三阶段）**：谜题型（谜题 → 线索 → 反转 → 原理 → 收束）/ 推导型（起点 → 第一步 → 展开 → 结论 → 边界）/ 对比型（并排 → 差异聚焦 → 代价 → 适用边界 → 收束），`Project.narrative_pattern` 持久化（迁移 `8a4e8395771c`），plan / plan_section / script 的 payload.narrative 携带节拍序列，提示词要求 outline 与镜头对齐节拍。真实 LLM 实证（谜题型 + NMS 主题）：outline 五段精确对齐节拍功能——「一个物体一百个框」（谜题）→「直觉做法的坑」（线索）→「重叠才是判据」（反转）→「IoU 贪心压制」（原理）→「框是投票不是废票」（收束）。流式层加了响应完整性检查（未收到 [DONE] 的断流视为可重试——截断的 JSON 只会产生误导性的解析错误）。
44. **多套设计令牌风格（PRD 第三阶段）**：`palettes` 扩到八套主题（新增绯红 crimson / 冰蓝 ice / 金辉 gold / 薄荷 mint），每套完整覆盖六个强调角色色。因为 TS 的 `PALETTE_NAMES` 与渲染组件全部从令牌 JSON 读取、前端样式下拉读同一来源，新增主题只改 JSON + 同步 Python `StylePalette` Literal 一行——这正是「新主题只改 JSON，两侧自动跟随」的令牌架构收益；新主题整帧 golden（`tokens_crimson`，与 `tokens_amber` 同版面不同配色）钉住主题级视觉一致性。
45. **视觉自检升级：相邻帧对评审运动（PRD 第三阶段）**：评审静帧从三个分散采样点扩为四帧——中段采样点后紧跟 t+0.03×时长的相邻帧（pair_head / pair_tail 角色），CRITIQUE 清单新增 motion 维度：对比帧对评审运动连续性（瞬移 / 闪烁 / 元素突现突消）与「变化本身是否承载解释」（运动语法的要求）。采样策略的改动由 `test_render_critique_frames_*` 两个测试的帧序列与 role 断言守护。
46. **成片质量检测（PRD 第三阶段·渲染与导出）**：导出成功后 `run_video_qc` 对成片跑 ffmpeg `blackdetect`（pix_th 0.04——深色主题的背景亮度约 6%，默认 0.10 会整片误判为黑）与 `silencedetect`（-40dB / 0.5s）加 ffprobe 规格，`core/video_qc.py::summarize_qc` 判定：黑段 ≥1.5s、静音段 ≥4s 出 warning，无视频流 / 零时长出 error。判定是纯逻辑（ffmpeg 行输出的解析函数可单测），结果存 `RenderJob.qc`（迁移 `e963b24bb45c`），导出成功的横幅里显示（问题逐条 / 合格显示规格一行）。真实导出实证：黑帧误报（深色主题）在阈值修正后消除，未配音镜头的静音被正确检出。
47. **收获门禁自动化（PRD §5.4 / §12 第三阶段）**：`scripts/harvest-component.mjs` 把收获管线的三步自动化编排——① 契约检查（复用 component-registry 的 audit，失败汇总输出）；② 确定性渲染（同一 golden 帧连续渲染两次、PNG sha256 字节一致——组件契约「是 time 的纯函数、相同输入得到相同画面」由真实渲染验证而非依赖自觉；Remotion 渲染与 PNG 编码都是确定性的，字节级比对成立）；③ 视觉回归基线存在。三步全过才允许进入注册表走组合通道。feature_map 全链冒烟通过（两次渲染 sha256 一致），不存在组件的负向路径 exit 1。
48. **统一响度（PRD 第三阶段·音乐与音效层）**：导出收尾的单通 `loudnorm`（`render.normalize_loudness`，EBU R128 目标 -16 LUFS / TP -1.5 / LRA 11），在拼接与 BGM 混音之后、质量检测之前执行——顺序保证响度归一不干扰静音判定。真实导出实证：成片综合响度从 -19.9 LUFS 归一到 -16.2 LUFS，QC 保持零问题。
49. **自然语言自定义组件（PRD 第四阶段）**：`POST /api/components/generate` 的编排——Director.generate_component 按 COMPONENT_SYSTEM 生成（key 合法性、六字段完整性校验）→ harvest.apply_generated_component 应用（复用 scaffold 的幂等锚点插入，LLM 的 props_ts / python_props / component_tsx / catalog_props 替换骨架占位）→ harvest.audit_component 契约检查。失败反馈循环 ≤3 次（FAIL 清单拼进修复指令）。生成物只在工作区（人工评审 = git diff + 提交）；编排测试替换 apply / audit 不碰仓库；真实全链实证：mock 生成 attention_bars → 真实 scaffold 落 11 登记点 → audit 1/1（演示产物已还原）。阶段四验收「用户不编写代码创建自定义动画组件」的闭环由此成立（真实 LLM 生成的组件质量由验收运行评估）。
50. **项目分享导出与导入（PRD 第四阶段）**：`GET /{id}/share` 下载分享包 JSON（元数据 + 全部分镜含场景 + 素材 key 清单 + 自定义模板定义），`POST /projects/import` 新 id 重建——场景直接可用（预览与导出即通），自定义模板重建重映射，素材同实例直接命中存储、跨实例给缺失清单。真实链路实证：论文项目（5 镜含场景）导出 → 导入零缺失。
51. **组件分享（PRD 第四阶段）**：`GET /api/components/{key}/share` 从仓库提取已登记组件的四个片段为分享包（TSX 实现——路径从 builtins 的 import 解析，因为组件可能合并放在领域文件里；schema 的 props 块、Python props 类、目录条目用锚点正则抽取），`POST /api/components/import` 应用到工作区（复用 harvest.apply 的幂等锚点插入）并跑契约检查；同名冲突 409。导入演练真实暴露并修复了 scaffold 的清单锚点漂移（prompts 清单被格式化拆行后第一锚点失配 → 兜底锚点），门禁的 audit 恰好把它抓住——收获管线「检查 → 失败反馈修复」的闭环自证。真实往返实证：feature_map 提取（366 行 TSX 全文 + 三片段）→ 改 key 导入 → audit 通过 → 演示产物还原。
52. **阶段四验收交付：真实 LLM 生成的 iou_demo 组件**：自然语言描述「IoU 交并比演示组件」→ 真实 LLM 一次生成完整登记（schema props 16 字段全带中文注释、TSX 实现 300+ 行含 IoU 几何计算与交集高亮）→ 人工评审修正令牌名幻觉（LLM 用了不存在的 success/warning/spacing 档位）→ 全 workspace 编译通过 → golden `iou_demo` 钉住渲染（双框叠加、交集高亮、IoU 数值条 0.24 按几何自动算）→ 收获门禁三步全过（契约 / 确定性渲染两次字节一致 / 基线）。组件正式进入注册表，组合通道可用。
