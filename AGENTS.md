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
| `packages/scene-dsl` | Scene DSL zod Schema（TS），前后端契约的唯一事实来源；`tokens/design-tokens.json` 是设计令牌的唯一事实来源 |
| `packages/animation` | 动画组件注册表 + `SceneRenderer` + 字幕层，web 预览与成片共用 |
| `scripts/services.sh` | Docker 本地服务管理（PostgreSQL / Redis / MinIO + api / web / worker 开发容器） |

## 常用命令

开发环境全部跑在 Docker 里：先 `scripts/services.sh start`，再用 `scripts/services.sh exec <命令>`（或 `scripts/services.sh shell` 后直接执行）。

| 命令 | 用途 |
|---|---|
| `pnpm dev` / `pnpm worker` | 宿主机直跑（不用 Docker 的方式）：web :3000 + api :8000 并行启动 / Celery worker |
| `scripts/services.sh start` / `stop` / `restart` | 启动 / 停止 / 重启开发环境（PG / Redis / MinIO / API / Web / Worker） |
| `scripts/services.sh status` / `logs` | 查看容器与健康状态 / 跟踪日志 |
| `scripts/services.sh exec pnpm typecheck` / `pnpm lint` / `pnpm build` | 全 workspace 类型检查 / lint / 构建 |
| `scripts/services.sh exec pnpm --filter @videomaker/api test` | 后端 pytest 全量（`uv run pytest -q`：unit + integration + e2e） |
| `scripts/services.sh exec pnpm --filter @videomaker/api test:unit` / `test:integration` / `test:e2e` | 只跑某一层（`uv run pytest -q -m <layer>`） |
| `scripts/services.sh exec pnpm --filter @videomaker/api check` | ruff check + ruff format --check + `import app.main` 冒烟（含 migrations） |
| `scripts/services.sh exec pnpm --filter @videomaker/api migrate` | 应用数据库迁移（`alembic upgrade head`） |
| `scripts/services.sh exec pnpm --filter @videomaker/api db:revision "message"` | autogenerate 新迁移 |
| `scripts/services.sh exec pnpm render:studio` | Remotion Studio 预览合成 |
| `pnpm test`（或容器内 `scripts/services.sh exec pnpm test`） | 前端纯逻辑测试（node test）：动画锚点、公式与视频换算、设计令牌解析、渲染代码无硬编码视觉值、撤销历史状态机 |
| `scripts/services.sh exec pnpm --filter @videomaker/render visual` | 视觉回归：golden scene 渲染后与 baseline 做像素对比（`visual:update` 仅限开发容器内，更新后随 provenance.json 一起提交） |

后端命令也可在容器内 `cd apps/api && uv run ...` 执行。LLM 连通性冒烟：`scripts/services.sh exec sh -c "cd apps/api && uv run python -m scripts.llm_smoke"`；第一阶段验收全流程：`scripts/services.sh exec sh -c "cd apps/api && uv run python -m scripts.acceptance"`（真实 LLM，约 5 分钟）。

## 关键规则

### Scene DSL（前后端契约）

- `packages/scene-dsl/src/schema.ts` 是唯一事实来源；修改它时必须同步 `apps/api/app/schemas/scene.py` 的 Python 校验模型，并提升 `DSL_VERSION`。
- 新增元素组件需登记：`ELEMENT_PROP_SCHEMAS`、`elementSchema` 联合类型、`packages/animation` 的组件实现（`builtins.ts` 注册）、`apps/api/app/schemas/scene.py`，以及给 LLM 看的目录（`catalog.py` 的 `ELEMENT_CATALOG` / `BOX_PROPS` 与 `prompts.py` 里的元素列表）和布局 lint 的类型集合（`layouts.py` 与 `layouts.ts` 的 overlap 豁免 / 容器 / 文字类型集合，两侧保持一致）。可选字段不要给 zod 默认值（Pydantic 侧写 `None` 并靠 `exclude_none` 丢掉），历史场景的规范化输出才不会多出键。收获门禁（PRD §5.4，第三阶段）把管线编排成一个脚本：`scripts/harvest-component.mjs <type> [golden]` 依次跑契约检查（登记链 audit）→ 确定性渲染（同一 golden 帧渲染两次，PNG 字节一致——「相同输入得到相同画面」由真实渲染验证）→ golden 基线存在；三步全过打印「门禁通过」，任何一步失败 exit 1 并指明要修什么。新组件（人工或收获管线产出）进注册表前都跑它。
这套登记链由收获管线的两个脚本守护（PRD §5.4）：`scripts/scaffold-component.mjs <name> [说明]` 在全部登记点生成最小可编译骨架（幂等，可重复执行），`scripts/component-registry.mjs [type]` 做契约检查——`packages/animation/src/registry-audit.test.ts` 让任何一处手工遗漏直接变红；改登记点结构（锚点行、清单内容）时要同步这两个脚本的锚点。
- 时间字段单位统一为「秒」，fps 固定 30（`apps/render` 的 `FPS`），画布 1080×1920。
- 校验入口 `parseScene()` / `validate_scene()`，失败返回 `[{ path, message }]`；该结构可直接回传给 LLM 修复，最多 3 次，超限保留上一个可用版本。
- 颜色字段（`color` / `stroke` / `fill` / `bracketColor` / `canvas.background`）写设计令牌名或 `#RRGGBB`，`fontSize` 写字阶令牌名或像素值；其他写法（颜色单词、`rgb()`）校验不通过。
- 图上标注（`image.annotations`）按图片实际显示的画面定位：`imageContentBox`（`packages/animation/src/image-fit.ts`）按 `fit` 与 `aspectRatio` 算出画面在元素盒里的位置，没给宽高比时当作铺满元素盒。工作台插入或更换图片时带上素材的宽高比（`assetAspectRatio`），否则有留白的图上标注对不准。`image` 的 cover 模式裁剪到元素盒（`clipPath`），contain 不加裁剪——去掉裁剪图片会溢出盖住旁边的内容。
- 公式（`formula` 元素与布局原型的 `formula` 槽位）写 LaTeX 源码，由 KaTeX 排版；格式按内容自动识别，历史 Unicode 公式保持纯文本路径。识别与语法检查在 TS（`packages/animation/src/formula.ts`）与 Python（`apps/api/app/core/formula.py`）两侧必须等价，改一侧要同步另一侧。`katex.min.css` 在 `apps/web` 与 `apps/render` 各自引入；成片渲染等 KaTeX 字体与图片素材就绪后才挂载渲染器（`SceneComposition.tsx` 的 `useSceneAssetsReady`；Remotion 不会自动等 SVG `<image>`），不要去掉这层等待。

### 设计令牌（风格硬契约）

- 唯一事实来源是 `packages/scene-dsl/tokens/design-tokens.json`：TS 经 `packages/scene-dsl/src/tokens.ts` 读取，Python 经 `apps/api/app/core/tokens.py` 读取同一文件。不要在任何一侧另存令牌值。
- 令牌覆盖颜色（静态色 + 随 `style.palette` 切换的强调色）、字族 / 字阶 / 行高 / 字重、间距 / 圆角 / 描边宽度 / 安全区、缓动 / 时长刻度 / 错峰间隔。
- 渲染代码只能消费令牌：`packages/animation` 的组件通过 `tokens` prop 取值（由 `SceneRenderer` 注入），字幕层同理；布局原型（`layouts.ts` 与 `layouts.py`）物化出的颜色与字号是令牌名，不是色值。`tokens.test.ts` 扫描源码，拒绝组件里出现硬编码色值与字号。
- 配色主题（多套设计令牌风格，PRD 第三阶段）：`palettes` 从四个基础强调色扩到八套主题（emerald / blue / violet / amber / crimson 绯红 / ice 冰蓝 / gold 金辉 / mint 薄荷），每套覆盖 accent / warm / blue / warmLight / danger / dangerLight 六个角色——新增主题只改 JSON 的 `palettes` 并同步 `scene.py` 的 `StylePalette` Literal（`test_tokens.py` 守护两侧一致）；前端样式下拉读 `PALETTE_NAMES` 自动跟随；新主题的整帧渲染由 golden `tokens_crimson` 钉住（amber 并存，两主题同一版面）。
- 配色在渲染时按 `scene.style` 解析，换配色即时作用于全片；字号缩放与动效强度在物化时烙入几何与动画时间，改这两项要靠 `POST /api/projects/{id}/apply-style` 重新物化。不要绕过这个分工。
- 新增 / 调整令牌只改 JSON，TS、Python 与 LLM 目录（`catalog.token_reference()`）自动跟随；新增配色还需同步 `apps/api/app/schemas/scene.py` 的 `StylePalette`，`tests/unit/test_tokens.py` 守护两侧一致。
- 画幅（竖屏 9:16 / 横屏 16:9，PRD §5.8.1）随画布走：顶层的 `canvas` / `safeArea` / `zones` / `layouts` 是默认竖屏，`frames["16:9"]` 是横屏的一整套。`createTokens(raw, style, canvas)`（TS）与 `resolve_tokens(style, canvas)`（Python）按画布尺寸匹配画幅后叠加。布局原型（五个原型 + Manim 版式）、字幕层的几何只从 `tokens.layouts` 读，不要在两侧写死坐标；新增画幅 = 在 `frames` 里加一组同构的键并补横屏 golden（`tests/unit/test_tokens.py`、`tokens.test.ts` 守护键一致）。服务端物化、lint 与安全区钳制都要把场景画布传进去（`materialize_layout(..., canvas=...)`、`clamp_to_safe_area` / `lint_layout` 自己读 `scene.canvas`）。
- 给模型的画布、安全区与分区说明由 `catalog.frame_guide(canvas)` 生成，放在 payload 的 `frame_guide` 里；提示词里不要写死竖屏坐标。`Director.scene(canvas=...)` 带上项目画布（`_project_canvas`），`_normalize_scene` 按它强制场景画布；修改场景沿用场景自己的画布。

### 渲染与预览

- web 预览与 Remotion 成片必须共用 `packages/animation` 的 `SceneRenderer` 与字幕层；不要在 `apps/web` 或 `apps/render` 内另写渲染逻辑。
- 视频不画在 SVG 里：`SceneRenderer` 通过 `videoRenderer` 把 `video` 元素交给宿主（预览 `HtmlVideo`，成片 `OffthreadVideo`），画在 SVG 下方的视频层；位置换算只在 `packages/animation/src/video.ts`。`media://key` 的文件名规则（`mediaFileName`）TS 与 Python（`app/core/media.py`）必须一致，改一侧要同步另一侧。
- 文本度量走 canvas `measureText`，font 简写统一经 `canvasFontSpec`（`packages/animation/src/text-metrics.ts`）生成：canvas 不认 `medium` 字重关键字，Chrome 会拒绝整条赋值并沿用上一次的字体，medium 字重的文字（字幕层）换行就会全错。不要在别处直接拼 `ctx.font`。
- 渲染器只在 `VideoLayer`（位于时间轴 `VideoTimeContext.Provider` 之下）里调用，不要在 `SceneRenderer` 里直接调用：`HtmlVideo` 靠 context 读场景时间，hooks 落到 Provider 之上就会一直读到 0、视频永远停在第 0 帧。预览宿主要传 `playing`，视频在时间轴停住时精确停在对应帧、播放时自己走（偏差超过 0.12s 才校正）。
- 分镜旁白修改后，旧配音与字幕自动失效，需重新配音；不要绕过该状态判断。
- 字幕样式（PRD §5.7.2）是项目级设置：存在 `Project.subtitle_style`（`SubtitleStyleIn` 校验颜色必须是令牌名或 #RRGGBB、高亮词去重限量，`to_storage()` 丢掉未设字段），导出时进每个分镜的 props（内容哈希包含它：改样式 = 重新渲染，不命中旧片段缓存）。渲染在 `packages/animation` 的 `SubtitleLayer`（`style` prop，预览与成片共用）；关键词高亮切分是纯函数 `subtitle-style.ts::highlightSegments`。缺省样式与不传样式的渲染完全一致（golden `subtitle_portrait` 钉住），样式化渲染由 golden `subtitle_styled` 钉住。顶部位置贴安全区上缘、会与镜头标题同区（适合无标题画面），UI 与文档都要说明。
- 配音参数（PRD §5.7.1）：四种声音风格是 `tts.py::VOICE_STYLES` 一张表（音色 / 语速 / 音量 / 音调的一组缺省值），解析只走 `resolve_speech`（显式 > 风格预设 > 分镜上次配音 > 系统缺省；显式选了风格就整套生效）。取值存 `Shot.voice_style` / `voice_rate`（`voice` 存实际用的完整音色 id）；音频缓存键包含全部发声参数，改语速或风格就是新音频。用户输入错误（未知风格、未知音色、语速格式）抛 `ValueError` → 400，合成本身的失败才是 `TTSError` → 502（含配音文件上传失败——上传边界把存储异常包成 `TTSError`）。新增风格 / 音色只改 `VOICE_STYLES` / `VOICES`，前端 `TTS_STYLES` / `TTS_VOICES` 与提示词目录跟随。
- 场景动画模板（PRD §5.4）与组合优先检索：内置模板在 `core/scene_templates.py::SCENE_TEMPLATES`（关键词 + 参数说明 + 参数化 build，产物是 layout 原型 slots + 动画清单——几何仍由布局系统物化，模板只决定结构与动的参数）。`generate_storyboard` 的 `_scene_payload` 按镜头文本（标题 / 知识点 / 画面描述 / 旁白 / 组件提示）做关键词检索（≥2 个命中才提示），命中时 payload.template_hint 携带套用说明，SCENE_RULES 要求导演优先按模板骨架组织画面、参数按镜头替换；components 点名 video / manim 时不套模板（视频片段是模板表达不了的具体形态）。Mock 导演命中 hint 时直接调 build 输出（与真实 LLM 的套用同源，测试据此断言）。新增模板只在 SCENE_TEMPLATES 登记；模板动画的 start/end 按 duration 比例换算，任何镜头时长都成立。
- 叙事留白（PRD §5.7.4）由内容模板声明静默节拍：`ContentTemplateSpec.lead_in / outro`（各内置模板按叙事性格给值，钳 0~3 秒；自定义模板无声明就无留白），`silence_for_shot(beats, index, total)` 是纯逻辑——第一镜旁白前留 lead_in、末镜音频后收束 outro，中间镜不留。`generate_tts` 按节拍给 `synthesize_shot` 传 beats：音频用 ffmpeg `adelay + apad` 补静默（`tts.apply_silence`，缓存键含节拍），词级时间戳按 lead 整体平移（`WordCue.offset`）——动画的 `at:"word:…"` 锚点仍指向真实语音；场景时长随音频拉长。测试约束照旧：conftest 的 `fake_silence_pad` autouse 假实现按节拍直接报告加长后的时长，真实滤镜链由人工验收。
- 叙事节拍模板（PRD 第三阶段）：`core/narrative.py::NARRATIVE_PATTERNS` 三种（谜题型 / 推导型 / 对比型），管「如何揭示」、与内容模板（管「讲什么」）正交。`Project.narrative_pattern`（迁移 `8a4e8395771c`）存 key，create / duplicate / PATCH 都会带上（PATCH 白名单校验，未知 key 400）；plan / plan_section / script 的 payload 带 `narrative`（节拍序列），PLAN 与 SCRIPT 提示词要求 outline 段落与镜头对齐节拍（不改顺序不增删），Mock 同样遵循（outline 段名 = 节拍名，测试据此断言）。前端在建项目对话框的「叙事节拍（可选）」单选。
- 内容模板（PRD §6）是项目级的一次性选择：`Project.template_key` 存内置 key 或自定义模板 "custom:<id>"（表 `content_templates`）。内置七种是 `core/templates.py::CONTENT_TEMPLATES` 单一事实来源（大纲骨架 + Hook 类型 + 给策划的提示）；导演的 plan / plan_section payload 带 `template_payload(template)`，提示词按 payload.template 要求 outline 遵循结构（Mock 导演同样遵循，测试靠它断言）。策划 outline 另存为自定义模板走 `POST /api/projects/{id}/save-template`，模板 CRUD 在 `/api/templates`；复制项目带 template_key。叙事节拍模板（如何揭示）属第二阶段。
- 分镜的结构操作（复制 `duplicate_shot`、拆分 `split_shot`、合并 `merge_shots`）都保留「第一个镜头」所在的那一行：它的场景、布局与版本历史不丢，其余各段是紧跟其后的新镜头（场景待生成）；版本来源记 `duplicate` / `split` / `merge`，新增来源要同步 `VERSION_SOURCE_LABELS`。拆分只是把旁白重新分段（各段拼接必须等于原旁白，忽略空白），切句与归段的纯逻辑在 `apps/web/src/lib/shots.ts`。合并只能是相邻的镜头。
- 单镜重新生成（`regenerate_shot`）只写这一个分镜（PRD §5.2.4：不影响其他已完成的镜头）；生成失败时上一版场景原样保留，接口返回 422 与校验问题，不要因为还留着旧场景就当成成功。
- 增删分镜的服务在 commit 之后用 `_reload_project` 重新载入项目再返回：内存里的分镜集合是追加时的顺序，身份映射里已有的项目不会再查一次就重载集合，接口会按错误的顺序返回。
- Manim 只以素材形式进入场景：`video` 元素写 `manim: {template, params}`，由 `app/services/manim.py` 渲染仓库内 `apps/api/manim_templates/` 的参数化模板并回填 `src`。不要让 LLM 或用户提交任意 Manim 代码；新增模板 = 新增一个 `Template` 场景文件 + 在 `TEMPLATES` 登记参数 Schema。模板不依赖 LaTeX（只用 Pango `Text`），文字字号按缩进竖屏画布后的可读性取（720p 下正文 ≥ 40）。任何测试都不真正运行 Manim：`conftest.py` 已换成假渲染与内存对象存储。
- 布局原型的标题按标题区自适应：`fit_title`（Python `layouts.py`）与 `fitTitle`（TS `packages/animation/src/text-metrics.ts`）必须等价——标题在 `zones.title` 里放不下时逐级退到更小的字阶（仍是令牌名）、盒子随行数长高并在标题区内居中，短标题的几何不变。改一侧要同步另一侧；取值由两侧单测与 golden `layout_long_title` 钉住。标题区只有 130px，不要给标题写固定 90px 高的元素。

- 组件分享（PRD 第四阶段）：`GET /api/components/{key}/share` 从仓库提取分享包（TSX 实现全文——实现路径从 builtins 的 import 解析，组件可能合并放在领域文件里；两侧 props 与目录条目用锚点正则抽取），`POST /api/components/import` 走 harvest.apply 应用到工作区并跑契约检查（同名冲突 409）。导入演练会暴露 scaffold 锚点与真实文件的漂移——audit 抓住后修锚点，这正是「检查 → 失败反馈修复」闭环的设计意图；每次导入演练后要还原生成物（git checkout 相关登记文件）。
- 项目分享（PRD 第四阶段）：`GET /api/projects/{id}/share` 导出分享包（`core/share.py` 的字段白名单——运行时状态 id / status / 封面不带走；分镜含生成好的场景、自定义模板完整定义、素材按对象 key 引用清单），`POST /api/projects/import` 新 id 重建（origins 走 `_write_brief` 写进 brief JSON；自定义模板重建为新 id 并重映射 template_key；素材按 key 匹配——同一实例直接命中对象存储，跨实例返回缺失清单）。分享包校验在 `validate_package`（kind / version / 主题非空），不合法 400。HTTP 头只能 latin-1：下载文件名的非 ASCII 字符替换为下划线。音频与配音产物不打包——导入后按旁白重新配音。
- 自然语言自定义组件（PRD 第四阶段）：（实践记录）真实 LLM 生成的组件常见的两类问题——令牌名幻觉（用了不存在的 color.success / tokens.spacing）与 props 片段形态偏差（给了 export const 而不是键条目）；修复回路的检查必须包含类型检查（staging 沙箱 tsc / apply 后的 `_workspace_checks`）而不仅是登记链 audit——文本级的 audit 抓不到 TS 语法与令牌名错误。真实生成的 iou_demo（IoU 双框叠加 + 交集高亮 + 数值条）经人工评审修正令牌名后入库，收获门禁三步全过（确定性渲染两次字节一致 + 与基线像素比对）。`POST /api/components/generate` {instruction} → 导演按 `COMPONENT_SYSTEM` 生成登记代码（key / 两侧 props / TSX 实现 / 目录说明，key 不与现有元素重名）→ `services/harvest.py::stage_generated_component` 落 staging（仓库 `.harvest/<key>/`，git 忽略）并在沙箱副本（packages 源码拷贝 + 生成代码插入）里跑编译与静态检查（`scripts/check-generated-component.mjs` 的 AST 纯度 / 导出 / 令牌幻觉检查）——**generate 不写工作区、不渲染**：dev server 不会热加载任何生成代码。检查失败把清单回传 LLM（`MAX_ATTEMPTS=3` 内）；通过返回分享包，用户显式 `POST /api/components/import` 走 `apply_and_audit` 应用到工作区（幂等 scaffold + 已有 props 就地替换）→ 契约检查 + 工作区编译，任何失败都回滚半成品登记（工作区回到应用前）。**应用到工作区的代码（git 未提交）人工评审后随仓库提交**——PRD 要求不在运行时执行未经评审的代码，构建期注册 + staging + 人工评审是硬约束。前端入口在素材页签的「AI 生成组件」（生成成功后点「应用到工作区」）。测试不碰真实仓库：编排测试替换 staging / apply_and_audit（验证生成 → staging → 显式应用 → 反馈循环），staging 与回滚的单测用临时目录 + 迷你工作区夹具跑真实 scaffold；真实全链（真实 LLM 生成 + sandbox tsc + scaffold 落库）由人工验收（生成后 git checkout 还原演示产物）。
- 统一响度（PRD 第三阶段·音乐音效层）：导出收尾在混音（BGM）/ 拼接之后、质量检测之前跑两遍 `loudnorm`（第一遍 `print_format=json` 测量、第二遍 `linear=true` 按实测参数加增益并统一 `-ar 48000`；EBU R128，目标 -16 LUFS / TP -1.5 / LRA 11——短视频平台标准；第二遍的滤镜参数名是 measured_thresh / offset，与 JSON 字段名不同），`render.normalize_loudness` 视频流 copy 只重编码音频，原地替换成片。有 BGM 与没有 BGM 的成片从此同一响度，多镜拼接的音量差也被拉平。真实导出实证：-19.9 → -16.2 LUFS。loudnorm 是真实 ffmpeg——测试不直接跑 `_export`（导出全流程由人工验收覆盖），无需假实现。
- 成片质量检测（PRD 第三阶段）：导出成功后对成片跑 ffmpeg blackdetect / silencedetect + ffprobe（`render.run_video_qc`），判定纯逻辑在 `core/video_qc.py`（`summarize_qc`：黑段 ≥1.5s、静音段 ≥4s 才提示；转场淡入淡出与叙事留白不会误报），结果存 `RenderJob.qc`（迁移 `e963b24bb45c`）供前端展示。**pix_th 必须是 0.04**：成片是深色主题（背景亮度 ~6%），默认 0.10 会把整片判成黑帧。检测是事后提示不是门禁（成片已生成）；conftest 的 `fake_video_qc` autouse 假实现保证测试不跑 ffmpeg，真实探测由真实导出验收。
- 导出任务的片段渲染按 `render_parallel`（默认 2，`render_concurrency` 是每个 Remotion 进程内部的分片并发）有界并行：只并行「缓存未命中」的片段；静态资源同步按文件 key 落盘、并行写没有冲突；AsyncSession 不进线程（进度在 await 点写库）。改导出编排时保持这三点，否则要么挤爆内存、要么打穿 bundle 目录、要么在子线程里用 DB 会话。
- Remotion CLI 从预构建 bundle 的 `public/` 起静态服务，那是 bundle 构建那一刻的快照：旁白音频与媒体库对象先安装到源码 `apps/render/public`（`install_audio_for_render` / `install_media_for_render`），`_run_remotion` 每次调用 Remotion 之前用 `sync_static_assets` 把本次 props 用到的文件补进 bundle。新增静态资源类型时在这里登记，否则 bundle 已存在时渲染会 404（预构建 bundle 上线后导出曾因此在第二镜起全部失败）。补进去的文件要和源码里的现行版本核对（大小 + 修改时间），变了就重拷：`install_media_for_render` 同理按对象大小核对。不要退回「文件存在就跳过」——重新配音后导出仍是旧配音、被写坏的片段一直留在 bundle 里，都是这样来的。
- 复杂动画的局部编辑（PRD §12 第二阶段）：场景级运动基元（camera / track / morph）的结构化参数面板在 `web/src/components/workbench/motion-editor.tsx`，挂在元素页签动画 JSON 区的「场景动画·结构化编辑」折叠块里——这些基元不属于单个元素，元素过滤后的动画 JSON 看不到 camera；面板改动走 `mutateScene` 校验通道，不要绕过它直接 PATCH 场景。元素级动画（move / fade_in / …）仍在 JSON 编辑器里编辑。
- 编辑器的缩放手柄只在 `SceneRenderer` 收到 `onElementResizeEnd` 时出现（成片渲染不受影响）：拖动过程中按实时盒子本地渲染，松手才交给宿主写回，一次缩放只产生一条撤销记录。角柄的几何在 `edit.ts::resizeFromCorner`（纯函数），不要在组件里另写一套。
- 导出前检查（PRD §5.8.4）是纯逻辑 `core/export_checks.py::run_export_checks`：空白场景（error）、元素越出画布、文字溢出、公式配对（`latex_issues`）、音频缺失、字幕越界与时长异常（warning）逐镜列出，服务层附带失败的导出任务残留；`GET /api/projects/{id}/export-checks` 供导出按钮先跑一遍，前端弹窗分 error / warning 两级、允许「仍要导出」。运动突变与音画不同步依赖逐帧分析，属第二阶段。
- 单独渲染镜头（PRD §5.8.2 场景预览）：`render_shot_clip` 按内容哈希（场景 + 字幕 + 配音 + 管线版本）缓存到 `renders/shots/`，`POST /api/shots/{id}/render` 命中缓存秒回、`GET /api/shots/{id}/clip` 用 FileResponse 流出；同步接口（单镜几秒到几十秒），与 AI 优化同一直航模式。真实渲染由 scripts/acceptance.py 验收。
- 安全区预设（PRD §7.3）是预览参考线的平台遮挡参考，不进成片也不改渲染：`web/src/lib/safe-areas.ts::SAFE_AREA_PRESETS` 是单一事实来源（抖音 / 视频号 / 哔哩哔哩 / 自定义，竖屏与横屏各一组比例，自定义可覆盖字段并钳 0~1、保证 top < bottom），工作区设置选择预设或自定义四条边（sessionStorage，会话级），`ScenePlayer` 的参考线按 `guideRect` 画。
- 发布辅助（PRD §5.8.5）：`core/publish.py` 是平台规格（douyin / bilibili / wechat-channels / auto）与极限词表的单一事实来源，`spec_check` 按成片实际探测（时长 / 分辨率 / 码率）算问题清单；文案存 `Project.publish_copy`（迁移 `b8d2f4a6c0e8`，AI 生成走 `Director.publish_copy`，极限词只提醒不替换；PATCH 可编辑，标签去 # 去重）。封面：`POST /{id}/cover` 从最后一次成片任意帧取图（`extract_cover`），标题叠加 `overlay_cover_title` 用 drawtext + 中文字体探测（`find_cjk_font`，配置 `cover_font_path`；探测不到降级为不加标题）。发布动作由用户手动完成，系统只产出素材。
- 质量指标（PRD §12）：埋点在 `services/metrics.py`（KINDS 白名单，业务成功落库后 record），聚合 `collect` 出创作完成率 / DSL 一次通过率（scene_generated 的 value = 修复尝试次数）/ 重新生成率 / 布局复用率等；`GET /api/metrics` 只读。新增可聚合指标时先在 KINDS 与 collect 里成对登记。指标是运营数据，第一阶段无 UI。
- 场景之间的转场只发生在导出拼接这一步：分镜片段本身不带转场（按内容哈希缓存），`concat_videos` 按 `scene.transition` 用 FFmpeg xfade / acrossfade 合成（滤镜图在 `app/core/transitions.py`，纯逻辑、可单测；转场时长不超过相邻两镜各自长度的一半）。预览只演「入场」这一半（`packages/animation` 的 `SceneEntrance`，叠在黑底上），方向必须与 xfade 的实际方向一致：fade 淡入、slide 从右侧滑入、wipe 从右侧揭开并向左移动；改了其中一侧要用真实渲染核对另一侧。
- 运动基元（PRD §5.3.8，DSL 1.6）：`track`（一个连续参数 t 经 `driven[]` 同时驱动多个元素的数值属性或 `format` 文本模板）、`morph`（target 连续变换成 `toElement` 的几何，文本在进度中点切换，toElement 被 target 替代不再渲染）、`camera`（场景级推拉摇移，`target` 固定 `"camera"`，`view` 是动画结束时的视窗；多段链式衔接，从上一段终点出发）。求值是纯函数 `packages/animation/src/motion.ts::applyMotionOverrides / resolveCameraView`：track / morph 在渲染前合并进元素 props（组件实现无感知），camera 输出 SVG viewBox 并同步换算视频层（`videoOverlayBox` 接收视窗）；字幕层不跟随镜头（`cameraSubtitleTransform` 把字幕贴住视窗相对位置）。这两个基元不进 `resolveElementState`——SceneRenderer 的 `elementAnimations` 按 target 过滤时把它们排除，别在别处按元素动画处理。被 node:test 直载的纯模块（motion.ts）不做无扩展名相对导入（`import "./timing.ts"`，`apps/render` 的 tsconfig 因此开了 `allowImportingTsExtensions`）；校验 TS（`sceneSchema` superRefine：camera target 字面量、track 的 driven 元素存在且 prop=text 必须用 format、morph 的 toElement 存在且双方非 arrow）与 Python（`_validate_cross`）两侧等价，golden `motion_track` / `motion_morph` / `motion_camera` 钉住逐帧几何。

### 素材库

- 素材是项目级的（`Asset`，`Project 1:N Asset`），对象 key 不可变：`assets/<项目 id>/<随机串>_<文件名>`（`app/core/assets.py::asset_key`）。同一个文件再传一次是另一条素材，不要做「覆盖更新」——引用旧素材的场景与历史版本必须始终指向同一份内容。
- 上传校验三道，缺一不可：扩展名分类 → 文件头签名核对（`sniff_signature`）→ 边读边计的大小上限（图片 15 MB / 视频 200 MB / 音频 30 MB）。只看扩展名会把改了后缀的可执行文件放进媒体库，预览与成片都会原样加载它。
- 场景通过 `media://<key>` 引用素材，预览、导出安装、成片渲染都复用既有的媒体链路，不要另写一套。仍被当前场景引用的素材不能删除（409 并列出分镜），不要绕过；存储对象一律在事务提交之后再删（`delete_asset`、`delete_project`）。
- 复制项目时素材在服务端复制成副本自己的对象，并改写场景、历史版本与封面里的引用（`_copy_assets` / `_rebind_scene`）：删除原项目会连带删掉它的素材，副本不能跟着断链。
- 测试不真正运行 FFprobe / FFmpeg：`conftest.py` 的 `isolated_media` 换成确定性假实现。`_STORAGE_MODULES` 必须列出所有直接调用 `get_storage()` 的模块（漏一个，测试就会打到真实 MinIO），`tests/unit/test_media.py` 有守护测试。它同时把渲染落盘目录（Remotion 的 `public/audio`、`public/media` 与 `renders/`）指到临时目录：e2e 的静帧渲染会把场景引用的媒体装进 `public/media`，不隔离的话假片段（16 字节的 ftyp 头）会留在真实目录里，之后真实导出拿到同名文件就渲染失败（`test_render_directories_are_isolated_in_tests` 守护）。
- 背景音乐（PRD §5.7.3）是项目级的：`Project.music` 存音频素材的对象 key 与音量 / 淡入淡出 / 裁剪 / 循环（`core/music.py::normalize_music` 规范化，`MusicIn` 校验素材必须是本项目的音频，`media://` 引用剥成裸 key 存储）。混音计划 `mix_plan` / 滤镜链 `afade_filter` 是纯函数（可单测），成片在拼接完成后的 `render.mix_music` 里合成（视频流 copy 只重编码音频，循环用 `-stream_loop`，amix `normalize=0` 不压低配音）；预览端按同一组参数在播放器里叠加 `<audio>`（`web/src/lib/music.ts` 的音量包络与 afade 同公式）。被设为背景音乐的素材不能删（409），复制项目时 BGM 的 key 改写成副本自己的对象。

### LLM

- LLM 只产出符合 Scene DSL 的 JSON，不生成可执行代码；提示词集中在 `apps/api/app/services/prompts.py`。
- 策划（`Project.plan`，PRD §5.2.2 的各部分）只有 `app/core/plan.py::normalize_plan` 一个规范化入口：LLM 输出、用户编辑（`PATCH /api/projects/{id}` 的 `plan`）、读取字段补全之前存的旧策划都经过它，不要在别处散写 `setdefault`。「只重新生成某一部分」走 `Director.plan_section`（`task="plan_section"`，`POST /api/projects/{id}/plan` 带 `section`），只替换指定部分，其余保持用户已经确认的内容。
- 论文解析（PRD 第三阶段）：上传 PDF → `POST /api/papers/extract`（multipart）→ 返回正文与创作简报，不落库（结果填充前端表单，确认后走正常建项目）。解析用 Docling（`services/papers.py::extract_pdf_markdown`，函数内懒加载——torch 与布局模型很重）：布局感知的双栏阅读顺序、表格转 Markdown；不要退回「按对象顺序抽文本」的 pypdf 式提取——论文解析是布局问题不是文本流问题。魔数 / 大小 / 空文本层校验与清洗限长在 `core/paper.py`（纯逻辑）；核心技术点的语义提取是导演 brief 任务的 kind="paper"。测试约束照旧：conftest 的 `fake_paper_parse` autouse 假实现（不下载模型权重、不推理），真实解析由真实论文上传验收。
- 创作要求（PRD §5.2.1）只有 `app/core/brief.py::normalize_brief` 一个规范化入口：提取（`Director.extract_brief`，`POST /api/projects/extract-brief`，不落库）、建项目与策划弹窗的自动保存都经过它。每个字段带来源 `origins`（`explicit` 用户填写 / `inferred` AI 推断或系统缺省）：只有显式字段可以覆盖推断结果，所以「用户给了什么」只算真正填了的——Pydantic 模型的缺省值不算（服务层用 `model_dump(exclude_unset=True)`），前端只把「显式且非空」的字段作为 `explicit` 交给后端。主题与受众同步到 `Project.topic` / `audience` 列，其余与来源一起存进 `Project.brief`；用户最初的输入存 `source_kind` / `source_content`（主题类型下输入框里写的就是输入本身，提取时不算定下的主题）。已有脚本走 `POST /{id}/import-script`（`Director.import_script`，一个段落一镜、忠于原文），不经过策划与脚本生成。输出比例由 `SUPPORTED_RATIOS` 决定（就是令牌里登记的画幅：竖屏 9:16、横屏 16:9），画布尺寸随 `brief.aspect_ratio` 写进 `Project.settings`；已经有生成好的场景后不能再改比例（`update_project` 返回 400），新旧场景的画布对不上就拼不成一条视频。
- 脚本字段（PRD §5.2.3）直接落在 `Shot` 上（`narration` / `visual` / `key_message` / `transition` / `components` / `duration`）。镜头的转场只认 `Shot.transition`：生成分镜与保存分镜时由 `apply_transition` 写进 `scene.transition`，不要让 LLM 或前端各自维护场景里的转场。
- LLM 调用走流式（`stream=true`）：read 超时只约束数据块之间的间隔，模型生成多久都不会整体超时（`openai_compatible.py` 的 `_post_stream` + `stream_content_lines` SSE 拼接，解析是纯函数可单测）；LLM 并发由 `llm_concurrency`（默认 1 = 串行）控制，生成分镜等并发路径共用这个上限——并发调大在账户限流的供应商上只会触发 429。429 的重试用限流专用长退避（15/30/60 秒）。
- `LLM_API_KEY` 为空时自动切换确定性 Mock 导演，全链路可不依赖真实 key 开发测试；`llm_provider` 字段标明来源。
- 技术内容审核（PRD §5.2.5）在生成分镜场景之前对脚本做技术检查：纯逻辑 `core/review.py::normalize_review` 是 LLM 输出的唯一规范化入口（level 白名单之外的降为 warning——错误级必须可信才能用于门禁、空 message 丢弃、shot_index 越界归 None），分级语义是 error 阻塞生成 / warning 提示复核 / suggestion 不影响流程。门禁在 `generate_storyboard`：首次生成（有要生成的镜头且非 regenerate）前跑 `Director.review_script`（`task="review"`，提示词 `REVIEW_SYSTEM` 按 PRD 的七个检查点），有 error 且 `confirmReviewErrors` 未带时抛 `ReviewBlockedError` → 409 带结构化问题清单；regenerate 不再审（旁白没变，之前生成过场景说明过了这道关口）。结果即时计算不落库（与导出前检查同口径）；前端「内容审核」按钮与 409 弹窗共用 `review-dialog`（三档分级呈现），Mock 审核按内容确定性探测（「100%」/「百分百」→ error、「绝对」/「必然」→ warning + 恒定 suggestion），改探测标记要同步集成测试。
- 视觉自检回路（`POST /api/shots/{id}/ai-refine`）：渲染静帧 → 多模态模型评审（`{score, verdict, issues[]}`）→ 按问题修改 → 复评，达标即停且只保留评分更高的版本。回路在 `Director.refine_scene`，静帧靠 `render_still` 复用预构建 bundle；评审清单改 `CRITIQUE_SYSTEM`，不要另写第二套评审逻辑。视觉自检升级（PRD 第三阶段）：取帧在中段采样点后追加一张相邻帧（`CRITIQUE_PAIR_OFFSET`，约 0.03 × 时长），frames 带 role（pair_head / pair_tail），CRITIQUE 清单的 motion 维度对比这对帧评审「运动是否连续（瞬移 / 闪烁 / 突现）与变化是否承载解释」——改取帧策略时 `_render_critique_frames` 与 `test_render_critique_frames_*` 两个采样断言要同步。

### 测试（apps/api/tests）

- 按目录分三层，标记由 `tests/conftest.py` 按目录自动打上：`unit/` 纯逻辑无 I/O；`integration/` 单个路由 → 服务层 → 测试库；`e2e/` 创作主流程（建项目 → 策划 → 脚本 → 分镜 → AI 优化）。新测试按此归位，不要在 `tests/` 根目录直接加文件。
- `conftest.py` 强制 `LLM_PROVIDER=mock`，任何测试都不得调用真实 LLM / edge-tts / Remotion；这些外部环节由 `scripts/acceptance.py` 人工验收。
- 前端纯逻辑放在不依赖 React 的模块里（如 `apps/web/src/lib/history-state.ts`、`packages/animation/src/*.ts`）并用 `node:test` 覆盖；测试文件以 `.test.ts` 结尾、用 `.ts` 扩展名导入，新文件要加进所在包的 `test` 脚本。`packages/animation` 里被测试直接加载的纯模块（`text-metrics.ts`、`scale.ts`、`image-fit.ts`）不要做运行时的相对导入：Node 不推断扩展名，而 `apps/render` 的 tsconfig 不接受带 `.ts` 扩展名的导入——组件与测试共用的工具函数并进同一个纯模块（刻度与折线图范围在 `scale.ts`），组件再从那里导入。
- integration / e2e 使用独立测试库 `videomaker_test`（每次会话重建，测试间按事务回滚隔离），PG 不可达时自动跳过；需要写库的 fixture 用 `db`，走 HTTP 用 `client`。
- API 侧数据库依赖只有 `app/api/deps.py` 的 `get_db` 一处，测试通过 `dependency_overrides` 整体替换；不要再新增第二个 `get_db`。

### 数据库与持久化

- Schema 变更一律走 Alembic 迁移；不要手改已应用的迁移文件，需要变更就新增迁移。
- SQLAlchemy 不跟踪 JSON 列的原地修改：更新 `shot.scene` 必须整体重新赋值（见 `_sync_scene_duration` 及回归测试 `tests/unit/test_shot_sync.py`）。
- 每条改变场景的落库路径都通过 `record_scene_version` 留版本（含当时的 `layout` 与修改说明 `note`）；新增来源要同步 `VERSION_SOURCE_LABELS`。工作台的自动保存提交全量字段：场景内容没变（只改旁白、标题）不记版本；撤销 / 重做 / 跳转历史后的保存带 `history_action` 与 `history_label`（来自 `useHistory` 的 `pendingNavigation`），版本来源记为 `history`，不要让它退化成「手动编辑」。用原生 SQL 更新 ORM 对象对应的行后，要显式 `db.refresh` 该对象（见 `refresh_project_duration`），否则同一会话里会读到旧值。

### 工具链与环境

- JS/TS 一律 pnpm（勿用 npm / yarn）；workspace 内部依赖写 `workspace:*`。
- Python 一律 `uv run`，勿直接用 pip。
- 本地开发环境用 `scripts/services.sh` + `compose.yaml` 管理，全部依赖（Node / Python / PG / Redis / MinIO / FFmpeg / Cairo / Pango）都在容器内；宿主机只需 Docker。
- `apps/api/.env` 从 `.env.example` 复制，已被 gitignore；不要提交任何密钥。

## 完成前验证

以下命令都在开发容器内执行（`scripts/services.sh exec ...`）；宿主机直跑时把前缀换掉即可（`pnpm ...`、`cd apps/api && uv run ...`）。

1. TS 侧改动：`scripts/services.sh exec pnpm typecheck && scripts/services.sh exec pnpm lint`。
2. Python 侧改动：`scripts/services.sh exec pnpm --filter @videomaker/api test && scripts/services.sh exec pnpm --filter @videomaker/api check`。
3. 改了设计令牌、Scene DSL、动画组件、布局原型或渲染管线：`scripts/services.sh exec pnpm --filter @videomaker/render visual` 确认 golden 对比结果——纯重构应与 baseline 像素一致，有意的视觉变化才用 `visual:update` 更新 baseline（仅限开发容器内，连同生成的 provenance.json 一起提交）并说明原因；必要时 `scripts/services.sh exec pnpm render:studio` 目视确认或跑 `scripts/services.sh exec sh -c "cd apps/api && uv run python -m scripts.acceptance"` 验收全流程。必须跑**全量**并以最后一次代码改动之后的结果为准：只跑 `--only=` 新增场景、或沿用改动之前的通过记录，都不算验证通过（`SceneComposition` 里的 `parseScene` 规范化曾让 layout 槽位默认值生效、改变了旧 golden 的画面，而当时只验证了新场景）。
