# VideoMaker

AI 算法内容视频创作工作台。产品定义见 `docs/PRD.md`，技术栈与架构决策见 `docs/tech-stack.md`。

当前进度：**四个阶段全部完成（PRD §12 路线图收官）**——输入算法主题（可选七种内容模板或自定义模板：概念科普 / 数学推导 / 算法流程 / 模型结构 / 算法对比 / 代码拆解 / 实验演示，均带开场钩子结构）→ AI 策划 / 脚本 / 分镜（Scene DSL 1.6，含运动基元 track / morph / camera：连续参数驱动多元素、元素变形、镜头推拉摇移；生成分镜前 AI 技术内容审核：算法概念 / 公式与变量 / 执行顺序 / 误导表达 / 无依据性能结论，错误 / 警告 / 建议三级呈现，error 需修复或确认忽略）→ 工作台预览与编辑（撤销重做、元素参数、AI 自然语言修改、字幕）→ AI 配音（edge-tts，支持音色 / 语速 / 四种声音风格预设）→ 字幕（逐句编辑 + 项目级样式：位置 / 字体 / 颜色 / 字号 / 描边 / 关键词高亮 / 动画）→ 背景音乐（时间轴音乐轨设置：音量 / 淡入淡出 / 裁剪 / 循环，导出时混入成片）→ 导出（导出前检查：空白场景 / 越界 / 文字溢出 / 公式异常 / 音频缺失 / 字幕与时长问题逐镜列出，错误 / 警告分级；支持单独渲染一镜成 MP4，产物按内容哈希缓存；导出收尾做统一响度与成片质量检测；多镜片段并行渲染）→ 发布辅助（任意帧封面 + 标题叠加、AI 发布文案一键复制、平台发布规格检查）与平台安全区预设（预览参考线，可自定义）；`GET /api/metrics` 输出创作完成率、DSL 一次通过率、重新生成率等质量指标 → Remotion 渲染 + FFmpeg 拼接 → 导出 1080×1920 MP4。第四阶段：自然语言生成自定义动画组件（LLM 生成登记代码 → 契约检查 → 人工评审 → 收获门禁：确定性渲染 + golden）、项目 / 模板 / 组件的分享导出与导入。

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
- **容器内跑 pytest 与 worktree 检出**：worktree 检出的 `.git` 是指向宿主机 gitdir 的指针文件，bind mount 进容器后不可达（容器内 `git rev-parse` / `git clone` 失败）。影响两处：`test_harvest_staging` 的真实克隆会自动退化为「复制工作树 + `git init` 快照」（断言不跳过）；`visual:update` 的 provenance `gitSha` 解析不了 git 时读 `GIT_COMMIT` 环境变量（CI 的 regen job 已这样传入），两者都取不到则记 null。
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

项目卡片展示基本信息：状态、全部分镜总时长、画幅比例与封面。导出成功后自动取成片首帧作为封面（存在 MinIO 的 `covers/` 下，经 `GET /api/media/{key}` 读取）。项目菜单里的「复制项目」（`POST /api/projects/{id}/duplicate`）会带上策划、样式、封面、全部分镜（场景、配音引用、字幕）与版本历史，副本的场景指向新的分镜 id，两边互不影响。

| 命令 | 说明 |
|---|---|
| `scripts/services.sh start` / `stop` / `restart` | 启动 / 停止 / 重启开发环境（PG / Redis / MinIO / API / Web / Worker） |
| `scripts/services.sh status` / `logs` | 查看容器与健康状态 / 跟踪日志 |
| `scripts/services.sh shell` / `exec <命令>` | 进入容器 shell / 在容器内执行命令 |
| `scripts/services.sh reset` | 删除容器与数据卷（清空数据库与 MinIO，谨慎；先确认项目名，`--yes` 跳过确认） |
| `pnpm dev` / `pnpm worker` | 不用 Docker 时宿主机直跑前端 + 后端 / Celery worker |
| `scripts/services.sh exec pnpm build` / `pnpm typecheck` / `pnpm lint` | 构建、类型检查、lint |
| `scripts/services.sh exec sh -c "cd apps/api && uv run pytest -q"` | 后端测试（unit / integration / e2e，后两层需要 PG）；`-m unit` 只跑单元测试 |
| `pnpm test` | 前端纯逻辑测试（node test）：动画锚点、公式 / 视频换算、设计令牌、撤销历史状态机 |
| `scripts/services.sh exec sh -c "cd apps/api && uv run python -m scripts.acceptance"` | 第一阶段验收全流程（真实 LLM） |
| `scripts/services.sh exec sh -c "cd apps/api && uv run alembic revision --autogenerate -m '...'"` | 新增数据库迁移 |
| `docker compose --profile studio up -d studio` | Remotion Studio：`http://localhost:3002` |

## 工作流与数据

```text
Project ──1:N── Shot（分镜：旁白 / 画面描述 / 核心知识点 / 入场转场 / 当前 Scene DSL / 配音 / 字幕）
                    └──1:N── SceneVersion（每次 AI 生成、AI 修改、用户修改都留版本）
Project ──1:N── RenderJob（导出任务；分镜片段按内容哈希缓存，改一个分镜只重渲一个）
```

- LLM 只产出受 Schema 约束的 Scene JSON；校验失败时把字段错误回传给 LLM 修复，最多 3 次，超限保留上一个可用版本。
- 画布预览与成片使用同一个 `SceneRenderer`（`packages/animation`），字幕层同样共用，保证预览一致。
- **撤销、操作历史与版本快照**：`Ctrl/Cmd+Z` 撤销、`Shift+Ctrl/Cmd+Z` 重做；检查器的「历史」页签列出本次会话的每一步操作（修改旁白、AI 修改、切换布局……），点任意一步可回到那一步做完之后的状态。服务端为每次场景修改保留版本（`GET /api/shots/{id}/versions`，含来源、修改说明与当时的布局），刷新或换会话后仍可恢复到任意版本（`POST .../versions/{v}/restore`）；恢复本身也记一条版本，所以恢复可以再撤销。撤销 / 重做 / 跳转历史落库的版本来源标为「撤销 / 重做」并写明被撤销的操作；只改旁白、标题不会多出场景版本。
- **内容输入与创作要求**：新建项目可以直接写主题、贴一段文字、选 Markdown / TXT 文件、贴已有视频脚本、公式或代码。「AI 提取创作要求」从输入里整理出技术主题、目标受众、预计时长、内容重点、表达方式与输出比例（例如一句话「从零开始讲解 GAE……制作一条 90 秒左右的抖音科普视频」→ GAE / 机器学习初学者 / 90 秒 / 数学推导和计算过程 / 技术科普 / 9:16）。每个字段标着「你填写」或「AI 推断」：推断结果可以直接改，改过的以你为准，再提取也不会被覆盖。带着已有脚本建项目时，脚本直接整理成分镜（一个段落一镜，旁白保留原文），之后可以在编辑器顶部「导入分镜」重新导入。目前只支持 9:16 竖屏，要求 16:9 会被明确拒绝而不是悄悄改成竖屏。
- **分镜的复制、拆分、合并与单镜重新生成**：选中一个分镜，检查器「分镜」页签顶部有四个操作。「复制镜头」把这一镜（场景、配音引用一并带上）复制成紧跟其后的新一镜；「拆分镜头」把旁白按句列出，勾选「新镜头从这里开始」决定在哪儿拆，第一段留在当前镜头上，其余成为紧跟其后的新镜头；「与下一镜合并」保留这一镜的场景，把下一镜的旁白与画面描述并进来；「重新生成场景」只换这一镜的场景，其他镜头不受影响，上一版留在「历史」里，在工作台里也可以直接撤销。这几种操作都会在版本历史里留下「复制镜头 / 拆分镜头 / 合并镜头 / 重新生成这一镜」的记录。
- **画布缩放与元素编辑**：画布可以缩放（按钮按档位，Ctrl / ⌘ + 滚轮连续缩放，点百分比回到「适应窗口」），放大后拖动滚动条平移。选中元素后四角有缩放手柄：拖动时对面的角不动，按住 Shift 锁定宽高比，松手才提交，一次缩放是一条撤销记录。元素面板的「层级」可以置底 / 下移一层 / 上移一层 / 置顶（后画的元素盖在先画的上面），与位置、尺寸、不透明度一样自动保存。
- **多轨时间轴**：画布下方是这一镜的时间轴——时间刻度、场景（含入场转场标记）、动画（每条动画一个色块，同一元素的高亮，点一下选中它）、旁白（配音后按词级时间戳分段）、字幕与音乐五条轨道和贯穿的播放头。在时间轴任意位置按下、拖动就是擦洗，方向键微调；轨道可以收起，给画布让出空间。
- **视频策划与脚本**：策划（标题、核心观点、目标受众、讲解逻辑、视频结构、预计时长、关键视觉演示建议、开场钩子）在工作台「策划」弹窗里可以直接改，改动自动保存；每一部分旁边的「重新生成」只让 AI 重写这一部分，其余保持不变。弹窗顶部的「创作要求」（目标受众、预计时长、表达方式、内容重点）同样可编辑、自动保存，生成策划与脚本都按它来写（没有策划时，时长取创作要求里的预计时长）。脚本给每个镜头带上核心知识点（`key_message`）、建议动画类型与入场转场（`transition`：无 / 淡入 / 滑入 / 擦除），在检查器的「分镜」页签可编辑；转场会写进场景的 `transition`。
- 分镜旁白修改后，旧配音与字幕自动失效，需要重新配音。
- **标题自适应**：布局原型里的标题放不进标题区（约 16 个字以上）时自动退到小一档的字阶并把盒子加高，不再因为「文本高度超过容器」校验失败；预览与成片、服务端与浏览器用的是同一套规则。
- **视觉自检回路**：工作台「AI 修改」页签的「AI 优化这一镜」把当前分镜渲染成 3 帧静帧（复用预构建 bundle），交给多模态模型按可读性 / 层级 / 构图 / 内容一致性 / 节奏打分并列出问题，再按问题修改、复评。达标即停，只保留评分更高的版本（`REFINE_MAX_ROUNDS`、`REFINE_SCORE_THRESHOLD` 可调）。

## Scene DSL

最小示例与字段说明见 `packages/scene-dsl/src/schema.ts`（TS，前端与渲染引擎的事实来源）与 `apps/api/app/schemas/scene.py`（Python 校验镜像）。校验入口：`parseScene()` / `validate_scene()`，失败时返回 `[{ path, message }]`。

**布局原型优先**：`Scene DSL 1.1` 起支持 `layout` 字段。LLM 只选择原型（`hero_statement` / `curve_annotation` / `bar_comparison` / `pipeline` / `token_attention`）并填写内容槽位，坐标、字号、间距、注释落点由 `packages/animation` 的原型实现计算；服务端在 LLM 输出进入系统时物化为元素并跑布局 lint（安全区 / 重叠 / 文本溢出 / 字号 / 对比度），失败时复用 `[{ path, message }]` 回传修复。旧的绝对坐标 `elements` 保留为 escape hatch。

**语义化编辑**：工作台「布局」页签可切换原型、调整信息密度（compact / normal / comfortable）、编辑 slots 后重新展开；元素页可锁定元素，AI 修改会强制保留锁定元素及其动画。项目级 `style_preset`（配色 / 字号缩放 / 动效强度）挂到 Project，生成新分镜时注入 Scene。

**设计令牌**：`Scene DSL 1.2` 起所有视觉值来自设计令牌，唯一事实来源是 `packages/scene-dsl/tokens/design-tokens.json`（颜色、字阶、间距 / 圆角 / 描边、缓动 / 时长刻度），TS 与 Python 读同一份文件。DSL 的颜色字段写令牌名（`"accent"`、`"muted"`）或 `#RRGGBB`，`fontSize` 写字阶名（`"title"`）或像素值；`SceneRenderer` 在渲染时按 `scene.style` 解析并注入每个组件，所以换一套配色即时作用于全片（包括 AI 生成的绝对坐标元素），字号缩放与动效强度则在物化时烙入、需「应用到全部分镜」重新物化。LLM 目录（`catalog.token_reference()`）直接由令牌文件生成。

**旁白对齐**：edge-tts 以 `WordBoundary` 合成，词级时间戳写入 `Shot.narration_cues`；字幕按真实语音边界聚合，动画可用 `at: "word:梯度"`（可带 `+0.3` 偏移）把窗口锚定到真实语音时间。

**视觉回归**：`scripts/services.sh exec pnpm --filter @videomaker/render visual` 渲染 35 个 golden scene（布局原型 + 长标题适配 + 绝对坐标 + 文本溢出 + 令牌驱动的非默认配色 + KaTeX 公式 + 视频层叠加 + 图片素材 + 折线图 + 图片标注 + 张量叠层 + 字幕层 + 横屏 16:9 版式 + 运动基元）并与 baseline 做 pixelmatch 对比，差异像素 > 0.1% 即失败。baseline 与 Linux 字体 / CPU 架构环境绑定，按架构分目录（`golden/baselines/linux-amd64`、`linux-arm64`）：`visual:update` 只允许在开发容器内执行（容器外需 `--force`），全量更新时自动写 `provenance.json` 记录字体 / Chrome / Remotion 版本，随 baseline 一起提交。

可用元素：`text` `formula` `bounding_box` `shape` `arrow` `coordinate_system` `function_curve` `flowchart` `bar_chart` `line_chart` `matrix` `image` `video`；动画：`move` `scale` `fade_in` `fade_out` `highlight` `draw` `text_change`。

**数据图表与图片标注**：`line_chart` 自带坐标轴、类目 x 轴与图例，可叠 1~6 条 series，y 轴没给范围时按数据取整刻度；`matrix` 用 `stack`（层数）与 `shape`（各维大小）表现张量；`image` 的 `annotations` 在图上画标注框 / 点标记与说明文字，位置按图片画面的比例填写，可用 `at` 设定到第几秒出现。工作台的元素面板可以直接编辑折线图数据（一行一条 series）、标注与层数 / 形状。

**公式排版（KaTeX）**：`formula` 元素与布局原型的 `formula` 槽位写 LaTeX 源码（不要加 `$` 定界符），例如 `\theta \leftarrow \theta - \eta\,\nabla J(\theta)`、`\frac{a}{b}`、`\sum_{i=1}^{N}`、`\begin{bmatrix}...\end{bmatrix}`，由 KaTeX 排版成出版级公式；公式不折行，超宽时整体等比缩小。格式按内容自动识别（含 LaTeX 命令即按 LaTeX 渲染），历史场景里的 Unicode 公式保持纯文本路径不变；也可以用 `format: "latex" | "unicode"` 显式指定。服务端在 LLM 输出进入系统时检查括号、`\left`/`\right`、`\begin`/`\end` 的配对，错误按 `[{ path, message }]` 回传修复。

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

**视频与媒体引用**：`video` 元素承载 Manim 数学动画片段或素材视频。`src` 写 `media://<对象 key>`（后端 `GET /api/media/{key}` 流式返回，支持 Range，可拖动进度条）或绝对 URL；成片导出时由导出任务把对象安装到 `apps/render/public/media/`，Remotion 侧按同一条文件名规则经 `staticFile` 引用。视频不画在 SVG 里：`SceneRenderer` 把它交给宿主注入的 `videoRenderer`，画在 SVG 下方的视频层——画布预览用 HTML video，成片用 `OffthreadVideo`（逐帧提取，结果确定）。因此视频在画面最底层，检测框、标注、文字等其它元素叠加在它上方。

**素材库**：工作台左栏的「素材」页签可以拖拽或选择文件，上传图片（≤ 15 MB）、视频（≤ 200 MB）、音频（≤ 30 MB）。服务端按扩展名分类后核对文件头签名（改了后缀的文件会被拒绝），用 ffprobe 读宽高与时长、用 ffmpeg 生成缩略图。点素材卡片上的「插入画布」把它加到当前分镜：在安全区内水平居中、按原始宽高比缩放，并避开已有的标题与说明；版式排得满时按能放下的最大尺寸放置，元素面板会说明怎么留出空间。也可以在元素面板的「来源」里给已有的 image / video 元素换一张素材。图片可以「设为封面」；仍被分镜引用的素材不能删除（会提示是哪几个分镜在用，并带过去）。首次上传前需要确认拥有素材的使用权。复制项目时素材一并复制，删除项目时连同对象一起清理。音频素材目前只支持上传与管理，在分镜里引用音频随背景音乐功能提供。

**场景之间的转场**：每个镜头的「入场转场」（无 / 淡入 / 滑入 / 擦除，脚本的 `transition` 字段，写在场景的 `transition` 里）在导出时由 FFmpeg 的 xfade / acrossfade 在相邻两镜之间叠化，画面与声音时长一致、不会错位；第一镜的转场是从黑场进入。转场只在拼接这一步合成，分镜片段本身不带转场，所以改一处转场不需要重渲任何镜头；叠化时长自动限制在相邻两镜各自长度的一半以内。工作台预览演的是这一镜的入场（叠在黑底上，方向与成片一致），分镜列表里标出每个镜头的转场。

**Manim 数学动画**：需要连续的数学运动（梯度下降迭代、分布随参数变化、矩阵变换整个平面）时，用 `video` 元素的 `manim` 字段引用内置模板，不需要写 `src`：

```json
{ "id": "clip", "type": "video", "props": { "x": 100, "y": 380, "width": 880, "height": 495, "manim": { "template": "gradient_descent", "params": { "learning_rate": 0.12, "steps": 8 } } } }
```

分镜生成、保存与 AI 修改时，服务端渲染片段、上传 MinIO 并回填 `media://manim/<模板>/<内容哈希>.mp4`；哈希由模板源码、参数、时长与配色决定，所以参数没变的片段不会重复渲染。内置模板在 `apps/api/manim_templates/`（`gradient_descent` / `gaussian` / `matrix_transform`），模板与参数清单见 `GET /api/manim/templates`；工作台的元素面板可以编辑参数并「立即渲染片段」。只有仓库内的参数化模板会被执行——LLM 与用户只填参数，不能提交任意 Manim 代码；渲染在独立进程组里运行，带 CPU 时间上限与超时（`MANIM_QUALITY` / `MANIM_TIMEOUT`）。模板只用 Pango 文字排版，不依赖 LaTeX。
