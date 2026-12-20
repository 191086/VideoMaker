/** 视觉回归 golden scenes。每个场景在固定帧渲染为 PNG，与 baseline 做像素对比。 */

const canvas = { width: 1080, height: 1920, background: "#0E1116" };

const base = (name, extra) => ({
  dsl_version: "1.2",
  scene_id: `golden_${name}`,
  title: `Golden ${name}`,
  duration: 8,
  canvas,
  transition: { type: "none", duration: 0 },
  narration_ref: `golden_${name}`,
  ...extra,
});

const curvePoints = [
  { x: -5, y: 15.4 },
  { x: -4, y: 10 },
  { x: -3, y: 5.8 },
  { x: -2, y: 2.8 },
  { x: -1, y: 1 },
  { x: 0, y: 0.4 },
  { x: 1, y: 1 },
  { x: 2, y: 2.8 },
  { x: 3, y: 5.8 },
  { x: 4, y: 10 },
  { x: 5, y: 15.4 },
];

const title = (text) => ({
  id: "title",
  type: "text",
  props: { x: 80, y: 220, width: 920, height: 90, text, fontSize: 56, fontWeight: "bold", align: "center", valign: "middle" },
});

/** 令牌驱动的场景：画布背景也用令牌名，渲染时按 style 配色解析。 */
const tokenCanvas = { ...canvas, background: "background" };

/**
 * 横屏画幅（PRD §5.8.1）：画布 1920×1080，安全区、分区与布局原型的几何取自令牌 frames["16:9"]。
 * 竖屏的顶层令牌是默认画幅，场景只要换画布就按横屏排。
 */
const wideCanvas = { width: 1920, height: 1080, background: "background" };
const wide = (name, extra) => ({ ...base(name, extra), canvas: wideCanvas });
/** 横屏的标题：放进标题区（x 96~1824、y 56~160），单行时垂直居中。 */
const wideTitle = (text) => ({ ...title(text), props: { ...title(text).props, x: 96, y: 63, width: 1728 } });

export const scenes = [
  {
    name: "hero_full",
    frame: 150,
    scene: base("hero_full", {
      elements: [],
      layout: {
        archetype: "hero_statement",
        slots: {
          kicker: "核心结论",
          headline: "梯度下降的本质，是沿损失曲面往低处走",
          sub: "每一步都沿着负梯度方向更新参数，直到损失不再明显下降。",
        },
      },
      animations: [],
    }),
  },
  {
    name: "hero_short",
    frame: 150,
    scene: base("hero_short", {
      elements: [],
      layout: {
        archetype: "hero_statement",
        slots: { headline: "为什么你的 loss 降不下去" },
      },
      animations: [],
    }),
  },
  {
    name: "curve_full",
    frame: 150,
    scene: base("curve_full", {
      elements: [],
      layout: {
        archetype: "curve_annotation",
        slots: {
          title: "为什么你的 loss 降不下去",
          chart: {
            points: curvePoints,
            xMin: -5,
            xMax: 5,
            yMin: 0,
            yMax: 16,
            xLabel: "θ",
            yLabel: "J(θ)",
          },
          annotation: { at: { x: 0, y: 0.4 }, text: "卡住了？" },
          formula: "θ ← θ − η · ∇J(θ)",
          caption: "学习率太大，会在谷底来回震荡",
        },
      },
      animations: [],
    }),
  },
  {
    // 标题放不进标题区时的适配：22 个字在 title 字号下折成两行、超出 130px 的标题区，
    // 于是退到 subtitle 两行，盒子长到 112 并在标题区内居中（与服务端 fit_title 的取值一致）。
    name: "layout_long_title",
    frame: 150,
    scene: base("layout_long_title", {
      elements: [],
      layout: {
        archetype: "curve_annotation",
        slots: {
          title: "从零开始讲解广义优势估计的数学推导与计算过程",
          chart: { points: curvePoints, xMin: -5, xMax: 5, yMin: 0, yMax: 16 },
          annotation: { at: { x: 0, y: 0.4 }, text: "最小值附近" },
        },
      },
      animations: [],
    }),
  },
  {
    name: "pipeline_full",
    frame: 150,
    scene: base("pipeline_full", {
      elements: [],
      layout: {
        archetype: "pipeline",
        slots: {
          title: "迭代流程",
          steps: [
            { label: "计算梯度", detail: "∇J(θ)" },
            { label: "更新参数", detail: "θ ← θ − η∇J(θ)" },
            { label: "判断收敛", detail: "否则继续迭代" },
          ],
          note: "每一轮都重复同样的三步，直到损失不再明显下降。",
        },
      },
      animations: [],
    }),
  },
  {
    name: "bar_comparison",
    frame: 150,
    scene: base("bar_comparison", {
      elements: [],
      layout: {
        archetype: "bar_comparison",
        slots: {
          title: "优化器怎么选",
          chart: {
            data: [3.2, 2.1, 1.4, 0.9, 0.6, 0.4],
            labels: ["SGD", "Momentum", "RMSProp", "Adam", "AdamW", "LAMB"],
          },
          annotation: { index: 3, text: "Adam 收敛最快" },
          formula: "θ ← θ − η · ∇J(θ)",
          caption: "不同优化器的收敛速度对比",
        },
      },
      animations: [],
    }),
  },
  {
    name: "token_full",
    frame: 150,
    scene: base("token_full", {
      elements: [],
      layout: {
        archetype: "token_attention",
        slots: {
          title: "注意力权重",
          tokens: [
            { text: "梯度", weight: 0.9 },
            { text: "学习率", weight: 0.7 },
            { text: "损失", weight: 0.5 },
            { text: "参数", weight: 0.4 },
            { text: "动量", weight: 0.6 },
            { text: "正则", weight: 0.3 },
          ],
          focus: 2,
          note: "注意力权重决定每个 token 对更新方向的贡献。",
        },
      },
      animations: [],
    }),
  },
  {
    name: "escape_chart",
    frame: 150,
    scene: base("escape_chart", {
      elements: [
        title("绝对坐标：损失曲线"),
        {
          id: "axes",
          type: "coordinate_system",
          props: {
            x: 100, y: 380, width: 880, height: 720,
            xMin: -5, xMax: 5, yMin: 0, yMax: 16,
            xLabel: "θ", yLabel: "J(θ)",
          },
        },
        {
          id: "curve",
          type: "function_curve",
          props: {
            x: 100, y: 380, width: 880, height: 720,
            xMin: -5, xMax: 5, yMin: 0, yMax: 16,
            points: curvePoints, smooth: true, areaFill: true, stroke: "#34D399",
          },
        },
        {
          id: "marker",
          type: "shape",
          props: { x: 528, y: 1058, width: 24, height: 24, shape: "circle", fill: "#F59E0B", stroke: "#FBBF24", strokeWidth: 3 },
        },
        {
          id: "callout",
          type: "arrow",
          props: { x: 540, y: 900, x1: 540, y1: 900, x2: 540, y2: 1050, stroke: "#F87171", strokeWidth: 3, head: "end" },
        },
        {
          id: "callout_text",
          type: "text",
          props: { x: 360, y: 780, width: 360, height: 110, text: "卡住了？", fontSize: 34, align: "center", valign: "middle", color: "#FCA5A5", fill: "#111827", stroke: "#F87171", strokeWidth: 2, radius: 14 },
        },
      ],
      animations: [
        { type: "fade_in", target: "title", start: 0, end: 0.4, easing: "ease_out" },
        { type: "draw", target: "axes", start: 0.3, end: 1, easing: "ease_out" },
        { type: "draw", target: "curve", start: 0.8, end: 2.6, easing: "ease_in_out" },
        { type: "fade_in", target: "callout", start: 2.8, end: 3.4, easing: "ease_out" },
      ],
    }),
  },
  {
    name: "escape_flow",
    frame: 150,
    scene: base("escape_flow", {
      elements: [
        title("绝对坐标：迭代闭环"),
        {
          id: "flow",
          type: "flowchart",
          props: {
            x: 120, y: 400, width: 840, height: 760,
            nodes: [
              { id: "a", label: "计算梯度", x: 80, y: 20, width: 680, height: 120 },
              { id: "b", label: "更新参数", x: 80, y: 300, width: 680, height: 120 },
              { id: "c", label: "判断收敛", x: 80, y: 580, width: 680, height: 120 },
            ],
            edges: [
              { from: "a", to: "b" },
              { from: "b", to: "c" },
              { from: "c", to: "a", label: "未收敛" },
            ],
            direction: "down",
            stroke: "#60A5FA",
            strokeWidth: 3,
          },
        },
        {
          id: "formula",
          type: "formula",
          props: { x: 80, y: 1250, width: 920, height: 90, text: "θₜ₊₁ = θₜ − η · ∇J(θₜ)", fontSize: 52, align: "center", valign: "middle" },
        },
      ],
      animations: [
        { type: "fade_in", target: "title", start: 0, end: 0.4, easing: "ease_out" },
        { type: "draw", target: "flow", start: 0.4, end: 3, easing: "linear" },
        { type: "fade_in", target: "formula", start: 2.8, end: 3.6, easing: "ease_out" },
      ],
    }),
  },
  {
    name: "text_overflow",
    frame: 150,
    scene: base("text_overflow", {
      elements: [
        title("文本溢出与中英混排"),
        {
          id: "body",
          type: "text",
          props: {
            x: 80, y: 360, width: 920, height: 520,
            text: "Gradient descent 的核心 intuition 是：沿负梯度方向更新参数 θ，直到 loss 不再明显下降。Supercalifragilisticexpialidocious 这种超长英文单词也必须被压回容器内。",
            fontSize: 40, color: "#F9FAFB",
          },
        },
        {
          id: "formula",
          type: "formula",
          props: {
            x: 80, y: 940, width: 920, height: 90,
            text: "θₜ₊₁ = θₜ − η · ∇J(θₜ) + λ·∇R(θₜ)",
            fontSize: 56, align: "center", valign: "middle",
          },
        },
        {
          id: "caption",
          type: "text",
          props: {
            x: 80, y: 1080, width: 920, height: 80,
            text: "CJK 标点、拉丁、数字混排也不应该撑破容器。",
            fontSize: 32, color: "#94A3B8", align: "center", valign: "middle",
          },
        },
      ],
      animations: [
        { type: "fade_in", target: "title", start: 0, end: 0.4, easing: "ease_out" },
        { type: "fade_in", target: "body", start: 0.3, end: 1, easing: "ease_out" },
        { type: "fade_in", target: "formula", start: 1, end: 1.6, easing: "ease_out" },
        { type: "fade_in", target: "caption", start: 1.4, end: 2, easing: "ease_out" },
      ],
    }),
  },
  {
    name: "bar_matrix",
    frame: 150,
    scene: base("bar_matrix", {
      elements: [
        title("柱状图与矩阵"),
        {
          id: "bars",
          type: "bar_chart",
          props: {
            x: 100, y: 380, width: 880, height: 560,
            data: [3.2, 2.1, 1.4, 0.9, 0.6, 0.4],
            labels: ["0", "1", "2", "3", "4", "5"],
            fill: "#60A5FA",
          },
        },
        {
          id: "matrix",
          type: "matrix",
          props: {
            x: 320, y: 1020, width: 440, height: 260,
            values: [[0.9, 0.1], [0.2, 0.8]],
            label: "参数矩阵 W",
          },
        },
        {
          id: "formula",
          type: "formula",
          props: { x: 80, y: 1340, width: 920, height: 70, text: "η = 0.01（学习率）", fontSize: 44, align: "center", valign: "middle" },
        },
      ],
      animations: [
        { type: "fade_in", target: "title", start: 0, end: 0.4, easing: "ease_out" },
        { type: "draw", target: "bars", start: 0.4, end: 2.2, easing: "ease_out" },
        { type: "fade_in", target: "matrix", start: 2, end: 2.8, easing: "ease_out" },
        { type: "fade_in", target: "formula", start: 2.8, end: 3.4, easing: "ease_out" },
      ],
    }),
  },
  {
    name: "dense_pipeline",
    frame: 150,
    scene: base("dense_pipeline", {
      elements: [],
      layout: {
        archetype: "pipeline",
        slots: {
          title: "六步训练流程",
          steps: [
            { label: "采样 batch", detail: "x, y ~ D" },
            { label: "前向传播", detail: "ŷ = f(x; θ)" },
            { label: "计算损失", detail: "L = ℓ(ŷ, y)" },
            { label: "反向传播", detail: "∂L/∂θ" },
            { label: "更新参数", detail: "θ ← θ − η∇L" },
            { label: "验证与早停", detail: "val loss" },
          ],
          note: "六个步骤也必须保持可读，不重叠、不溢出。",
        },
      },
      animations: [],
    }),
  },
  {
    // 与 escape_chart 相同的版面，但颜色 / 字号全部写设计令牌名，并按主题配色 + 字号放大：
    // 守护「更换令牌后全片风格一致变化」与渲染期的令牌解析。
    name: "tokens_crimson",
    frame: 150,
    scene: base("tokens_crimson", {
      canvas: tokenCanvas,
      style: { palette: "crimson", fontScale: 1.1, motion: "normal" },
      elements: [
        {
          id: "title",
          type: "text",
          props: { x: 80, y: 220, width: 920, height: 90, text: "令牌驱动：绯红配色", fontSize: "title", fontWeight: "bold", align: "center", valign: "middle", color: "text" },
        },
        {
          id: "axes",
          type: "coordinate_system",
          props: {
            x: 100, y: 380, width: 880, height: 720,
            xMin: -5, xMax: 5, yMin: 0, yMax: 16,
            xLabel: "θ", yLabel: "J(θ)",
          },
        },
        {
          id: "curve",
          type: "function_curve",
          props: {
            x: 100, y: 380, width: 880, height: 720,
            xMin: -5, xMax: 5, yMin: 0, yMax: 16,
            points: curvePoints, smooth: true, areaFill: true, stroke: "accent",
          },
        },
        {
          id: "marker",
          type: "shape",
          props: { x: 528, y: 1058, width: 24, height: 24, shape: "circle", fill: "warm", stroke: "warmLight", strokeWidth: 3 },
        },
        {
          id: "callout",
          type: "arrow",
          props: { x: 540, y: 900, x1: 540, y1: 900, x2: 540, y2: 1050, stroke: "danger", strokeWidth: 3, head: "end" },
        },
        {
          id: "callout_text",
          type: "text",
          props: { x: 360, y: 780, width: 360, height: 110, text: "卡住了？", fontSize: "callout", align: "center", valign: "middle", color: "dangerLight", fill: "inset", stroke: "danger", strokeWidth: 2, radius: 14 },
        },
      ],
      animations: [
        { type: "fade_in", target: "title", start: 0, end: 0.4, easing: "ease_out" },
        { type: "draw", target: "axes", start: 0.3, end: 1, easing: "ease_out" },
        { type: "draw", target: "curve", start: 0.8, end: 2.6, easing: "ease_in_out" },
        { type: "fade_in", target: "callout", start: 2.8, end: 3.4, easing: "ease_out" },
      ],
    }),
  },
  {
    // 与 escape_chart 相同的版面，但颜色 / 字号全部写设计令牌名，并使用琥珀配色 + 字号放大：
    // 守护「更换令牌后全片风格一致变化」与渲染期的令牌解析。
    name: "tokens_amber",
    frame: 150,
    scene: base("tokens_amber", {
      canvas: tokenCanvas,
      style: { palette: "amber", fontScale: 1.1, motion: "normal" },
      elements: [
        {
          id: "title",
          type: "text",
          props: { x: 80, y: 220, width: 920, height: 90, text: "令牌驱动：琥珀配色", fontSize: "title", fontWeight: "bold", align: "center", valign: "middle", color: "text" },
        },
        {
          id: "axes",
          type: "coordinate_system",
          props: {
            x: 100, y: 380, width: 880, height: 720,
            xMin: -5, xMax: 5, yMin: 0, yMax: 16,
            xLabel: "θ", yLabel: "J(θ)",
          },
        },
        {
          id: "curve",
          type: "function_curve",
          props: {
            x: 100, y: 380, width: 880, height: 720,
            xMin: -5, xMax: 5, yMin: 0, yMax: 16,
            points: curvePoints, smooth: true, areaFill: true, stroke: "accent",
          },
        },
        {
          id: "marker",
          type: "shape",
          props: { x: 528, y: 1058, width: 24, height: 24, shape: "circle", fill: "warm", stroke: "warmLight", strokeWidth: 3 },
        },
        {
          id: "callout",
          type: "arrow",
          props: { x: 540, y: 900, x1: 540, y1: 900, x2: 540, y2: 1050, stroke: "danger", strokeWidth: 3, head: "end" },
        },
        {
          id: "callout_text",
          type: "text",
          props: { x: 360, y: 780, width: 360, height: 110, text: "卡住了？", fontSize: "callout", align: "center", valign: "middle", color: "dangerLight", fill: "inset", stroke: "danger", strokeWidth: 2, radius: 14 },
        },
      ],
      animations: [
        { type: "fade_in", target: "title", start: 0, end: 0.4, easing: "ease_out" },
        { type: "draw", target: "axes", start: 0.3, end: 1, easing: "ease_out" },
        { type: "draw", target: "curve", start: 0.8, end: 2.6, easing: "ease_in_out" },
        { type: "fade_in", target: "callout", start: 2.8, end: 3.4, easing: "ease_out" },
      ],
    }),
  },
  {
    // 布局原型物化出的元素只带令牌引用：同一原型的默认动画结束帧下，紫色配色整体生效。
    name: "tokens_violet",
    frame: 150,
    scene: base("tokens_violet", {
      canvas: tokenCanvas,
      style: { palette: "violet", fontScale: 1, motion: "normal" },
      elements: [],
      layout: {
        archetype: "curve_annotation",
        slots: {
          title: "为什么你的 loss 降不下去",
          chart: {
            points: curvePoints,
            xMin: -5,
            xMax: 5,
            yMin: 0,
            yMax: 16,
            xLabel: "θ",
            yLabel: "J(θ)",
          },
          annotation: { at: { x: 0, y: 0.4 }, text: "卡住了？" },
          formula: "θ ← θ − η · ∇J(θ)",
          caption: "学习率太大，会在谷底来回震荡",
        },
      },
      animations: [],
    }),
  },
  {
    // KaTeX 出版级公式排版（LaTeX）：上下标、分式、求和、矩阵，以及超宽公式的自动缩放；
    // 同一场景里不带 LaTeX 特征的 Unicode 公式仍走纯文本路径。
    name: "formula_latex",
    frame: 150,
    scene: base("formula_latex", {
      elements: [
        title("参数更新规则"),
        {
          id: "update",
          type: "formula",
          props: { x: 80, y: 420, width: 920, height: 120, text: "\\theta_{t+1} = \\theta_t - \\eta\\,\\nabla_{\\theta} J(\\theta_t)", fontSize: "title", align: "center", valign: "middle" },
        },
        {
          id: "gradient",
          type: "formula",
          props: { x: 80, y: 620, width: 920, height: 160, text: "\\nabla_{\\theta} J(\\theta) = \\frac{1}{N}\\sum_{i=1}^{N}\\left(h_{\\theta}(x_i) - y_i\\right)x_i", fontSize: "formula", align: "center", valign: "middle" },
        },
        {
          id: "matrix",
          type: "formula",
          props: { x: 80, y: 840, width: 920, height: 220, text: "W = \\begin{bmatrix} w_{11} & w_{12} \\\\ w_{21} & w_{22} \\end{bmatrix}", fontSize: "formula", align: "center", valign: "middle" },
        },
        {
          id: "unicode",
          type: "formula",
          props: { x: 80, y: 1130, width: 920, height: 90, text: "θ ← θ − η · ∇J(θ)", fontSize: "formula", align: "center", valign: "middle" },
        },
        {
          id: "wide",
          type: "formula",
          props: { x: 80, y: 1250, width: 920, height: 90, text: "J(\\theta)=\\frac{1}{2N}\\sum_{i=1}^{N}\\left(h_{\\theta}\\left(x^{(i)}\\right)-y^{(i)}\\right)^2+\\frac{\\lambda}{2N}\\sum_{j=1}^{n}\\theta_j^2", fontSize: "formula", align: "center", valign: "middle" },
        },
      ],
      animations: [
        { type: "fade_in", target: "title", start: 0, end: 0.4, easing: "ease_out" },
        { type: "fade_in", target: "update", start: 0.2, end: 0.8, easing: "ease_out" },
        { type: "fade_in", target: "gradient", start: 0.6, end: 1.2, easing: "ease_out" },
        { type: "fade_in", target: "matrix", start: 1.0, end: 1.6, easing: "ease_out" },
        { type: "fade_in", target: "unicode", start: 1.4, end: 2.0, easing: "ease_out" },
        { type: "fade_in", target: "wide", start: 1.8, end: 2.4, easing: "ease_out" },
      ],
    }),
  },
  {
    // 视频层：video 元素画在 SVG 下方（OffthreadVideo 逐帧提取），标题、检测框与说明叠加在其上方；
    // media:// 引用在 Remotion 侧按 mediaFileName 落成 staticFile("media/<文件名>")。
    // 测试视频（testsrc2）带计时器与移动彩条，任意帧的内容都是确定的。
    name: "video_layer",
    frame: 45,
    scene: base("video_layer", {
      elements: [
        {
          id: "clip",
          type: "video",
          props: { x: 100, y: 420, width: 880, height: 495, src: "media://fixtures/test.mp4", fit: "contain", radius: 8 },
        },
        title("视频层与叠加标注"),
        {
          id: "box",
          type: "bounding_box",
          props: { x: 330, y: 540, width: 240, height: 180, stroke: "accent", strokeWidth: 4, label: "person 0.92" },
        },
        {
          id: "caption",
          type: "text",
          props: { x: 80, y: 970, width: 920, height: 80, text: "检测框与置信度叠加在推理视频上方", fontSize: "body", align: "center", valign: "middle", color: "muted" },
        },
      ],
      animations: [
        { type: "fade_in", target: "title", start: 0, end: 0.4, easing: "ease_out" },
        { type: "draw", target: "box", start: 0.6, end: 1.2, easing: "ease_out" },
        { type: "fade_in", target: "caption", start: 1.2, end: 1.8, easing: "ease_out" },
      ],
    }),
  },
  {
    // 图片素材：image 元素是 SVG <image>，Remotion 不会自动等它加载，SceneComposition 等它就绪才放行截图。
    // 少了这层等待，成片里就是一块空底色——像素对比能直接发现。
    // fixtures__test.png 是 640×360 的确定性色带图（8 条竖色带 + 白边 + 右下棋盘格）。
    name: "image_layer",
    frame: 45,
    scene: base("image_layer", {
      elements: [
        // 16:9 的图放进 4:3 的框（contain）：上下留出底色，顺带守护 fit 的换算。
        {
          id: "photo",
          type: "image",
          props: { x: 140, y: 520, width: 800, height: 600, src: "media://fixtures/test.png", fit: "contain", radius: 8, label: "图 1 · 卷积感受野" },
        },
        title("图片素材与标注"),
        {
          id: "caption",
          type: "text",
          props: { x: 80, y: 1220, width: 920, height: 80, text: "素材库里的图片作为 image 元素进入成片", fontSize: "body", align: "center", valign: "middle", color: "muted" },
        },
      ],
      animations: [
        { type: "fade_in", target: "title", start: 0, end: 0.4, easing: "ease_out" },
        { type: "fade_in", target: "photo", start: 0.3, end: 0.9, easing: "ease_out" },
        { type: "fade_in", target: "caption", start: 1.2, end: 1.8, easing: "ease_out" },
      ],
    }),
  },
  {
    // 折线图：自带坐标轴与图例，多条 series 依次画出；y 轴没给范围时按数据取整（这里是 0~1）。
    name: "line_chart",
    frame: 75,
    scene: base("line_chart", {
      elements: [
        title("训练损失随轮次下降"),
        {
          id: "loss",
          type: "line_chart",
          props: {
            x: 80, y: 400, width: 920, height: 620,
            series: [
              { name: "训练集", values: [0.92, 0.61, 0.44, 0.35, 0.3, 0.27] },
              { name: "验证集", values: [0.95, 0.7, 0.58, 0.53, 0.51, 0.5] },
            ],
            labels: ["1", "2", "3", "4", "5", "6"],
            xLabel: "epoch",
            yLabel: "loss",
            smooth: true,
          },
        },
        {
          id: "caption",
          type: "text",
          props: { x: 80, y: 1090, width: 920, height: 80, text: "验证集损失在后期回升：开始过拟合", fontSize: "body", align: "center", valign: "middle", color: "muted" },
        },
      ],
      animations: [
        { type: "fade_in", target: "title", start: 0, end: 0.4, easing: "ease_out" },
        { type: "draw", target: "loss", start: 0.4, end: 2.4, easing: "ease_in_out" },
        { type: "fade_in", target: "caption", start: 2, end: 2.6, easing: "ease_out" },
      ],
    }),
  },
  {
    // 图上标注按图片实际显示的画面定位（16:9 的图放进 4:3 的框，标注仍对准色带与棋盘格）；
    // 带 at 的标注到点才出现；cover 的画面比元素盒大，被裁进圆角框里（之前会溢出盖住旁边的内容）。
    name: "image_annotations",
    frame: 105,
    scene: base("image_annotations", {
      elements: [
        title("图片标注与 cover 裁剪"),
        {
          id: "figure",
          type: "image",
          props: {
            x: 80, y: 440, width: 600, height: 450, src: "media://fixtures/test.png", fit: "contain", radius: 8,
            aspectRatio: 16 / 9, label: "contain · 16:9 放进 4:3 的框",
            annotations: [
              { x: 0.1, y: 0.2, width: 0.25, height: 0.6, text: "色带 1~2" },
              { x: 0.88, y: 0.78, text: "棋盘格" },
              { x: 0.5, y: 0.5, width: 0.12, text: "画面正中", at: 3 },
            ],
          },
        },
        {
          id: "square",
          type: "image",
          props: { x: 740, y: 535, width: 260, height: 260, src: "media://fixtures/test.png", fit: "cover", radius: 8, aspectRatio: 16 / 9, label: "cover · 裁进方框" },
        },
        {
          id: "caption",
          type: "text",
          props: { x: 80, y: 960, width: 920, height: 80, text: "标注按画面的比例定位，可以设定到第几秒出现", fontSize: "body", align: "center", valign: "middle", color: "muted" },
        },
      ],
      animations: [
        { type: "fade_in", target: "title", start: 0, end: 0.4, easing: "ease_out" },
        { type: "fade_in", target: "figure", start: 0.3, end: 0.9, easing: "ease_out" },
        { type: "fade_in", target: "square", start: 0.6, end: 1.2, easing: "ease_out" },
        { type: "fade_in", target: "caption", start: 1.2, end: 1.8, easing: "ease_out" },
      ],
    }),
  },
  {
    // 张量：叠成 3 层表现一个维度，形状标注在右括号旁边；绘制时由前向后逐层出现。
    name: "tensor_stack",
    frame: 90,
    scene: base("tensor_stack", {
      elements: [
        title("权重张量 W"),
        {
          id: "tensor",
          type: "matrix",
          props: { x: 140, y: 520, width: 800, height: 400, values: [[0.9, 0.1], [0.2, 0.8]], stack: 3, shape: [3, 2, 2], label: "3 个 2×2 的矩阵叠在一起" },
        },
        {
          id: "caption",
          type: "text",
          props: { x: 80, y: 1060, width: 920, height: 80, text: "stack 表现张量的一个维度，shape 标注各维大小", fontSize: "body", align: "center", valign: "middle", color: "muted" },
        },
      ],
      animations: [
        { type: "fade_in", target: "title", start: 0, end: 0.4, easing: "ease_out" },
        { type: "draw", target: "tensor", start: 0.4, end: 2.2, easing: "ease_out" },
        { type: "fade_in", target: "caption", start: 2, end: 2.6, easing: "ease_out" },
      ],
    }),
  },
  {
    // 字幕层（竖屏）：块的宽度与落点取自令牌 layouts.subtitle，避开底部的平台 UI 遮挡区；长句自动折行。
    name: "subtitle_portrait",
    frame: 150,
    subtitles: [{ start: 0, end: 8, text: "每一步都沿着负梯度方向更新参数，直到损失不再明显下降" }],
    scene: base("subtitle_portrait", {
      elements: [],
      layout: {
        archetype: "hero_statement",
        slots: { kicker: "核心结论", headline: "梯度下降的本质，是沿损失曲面往低处走" },
      },
      animations: [],
    }),
  },
  {
    // 字幕样式（PRD §5.7.2）：顶部位置、宋体系、描边、金色文字、关键词高亮与升起入场；
    // 缺省样式与不传样式时渲染完全一致（见 subtitle_portrait）。
    name: "subtitle_styled",
    frame: 150,
    subtitles: [{ start: 0, end: 8, text: "每一步都沿着负梯度方向更新参数" }],
    subtitleStyle: {
      position: "top",
      font: "serif",
      color: "#FFE082",
      size: 36,
      strokeColor: "black",
      strokeWidth: 4,
      highlightWords: ["负梯度"],
      highlightColor: "accent",
      animation: "rise",
    },
    scene: base("subtitle_styled", {
      elements: [],
      layout: {
        archetype: "hero_statement",
        slots: { kicker: "核心结论", headline: "梯度下降的本质，是沿损失曲面往低处走" },
      },
      animations: [],
    }),
  },
  {
    // 横屏 hero：标题区在顶部、核心结论居中；字幕贴近底边，块宽比竖屏窄（不与画面同宽）。
    name: "landscape_hero",
    frame: 150,
    subtitles: [{ start: 0, end: 8, text: "每一步都沿着负梯度方向更新参数，直到损失不再明显下降" }],
    scene: wide("landscape_hero", {
      elements: [],
      layout: {
        archetype: "hero_statement",
        slots: {
          kicker: "核心结论",
          headline: "梯度下降的本质，是沿损失曲面往低处走",
          sub: "每一步都沿着负梯度方向更新参数，直到损失不再明显下降。",
        },
      },
      animations: [],
    }),
  },
  {
    // 横屏的曲线注释：图表占左侧，公式与说明排在右侧（竖屏里它们在图表下方）。
    name: "landscape_curve",
    frame: 150,
    scene: wide("landscape_curve", {
      elements: [],
      layout: {
        archetype: "curve_annotation",
        slots: {
          title: "为什么你的 loss 降不下去",
          chart: { points: curvePoints, xMin: -5, xMax: 5, yMin: 0, yMax: 16, xLabel: "θ", yLabel: "J(θ)" },
          annotation: { at: { x: 0, y: 0.4 }, text: "卡住了？" },
          formula: "\\theta \\leftarrow \\theta - \\eta \\,\\nabla J(\\theta)",
          caption: "学习率太大，会在谷底来回震荡",
        },
      },
      animations: [],
    }),
  },
  {
    // 横屏的流程图从左到右排开（竖屏是自上而下），节点等高、横向铺满轨道。
    name: "landscape_pipeline",
    frame: 150,
    scene: wide("landscape_pipeline", {
      elements: [],
      layout: {
        archetype: "pipeline",
        slots: {
          title: "迭代流程",
          steps: [
            { label: "计算梯度", detail: "∇J(θ)" },
            { label: "更新参数", detail: "θ ← θ − η∇J(θ)" },
            { label: "判断收敛", detail: "否则继续迭代" },
          ],
          note: "每一轮都重复同样的三步，直到损失不再明显下降。",
        },
      },
      animations: [],
    }),
  },
  {
    // 横屏 8 个 token 一行排开：chip 按剩余空间收窄，焦点描边贴着安全区左边界而不越出。
    name: "landscape_tokens",
    frame: 150,
    scene: wide("landscape_tokens", {
      elements: [],
      layout: {
        archetype: "token_attention",
        slots: {
          title: "注意力权重",
          tokens: [
            { text: "梯度", weight: 0.9 },
            { text: "学习率", weight: 0.7 },
            { text: "损失", weight: 0.5 },
            { text: "参数", weight: 0.4 },
            { text: "动量", weight: 0.6 },
            { text: "正则", weight: 0.3 },
            { text: "批次", weight: 0.5 },
            { text: "epoch", weight: 0.2 },
          ],
          focus: 0,
          note: "注意力权重决定每个 token 对更新方向的贡献。",
        },
      },
      animations: [],
    }),
  },
  {
    // 横屏的 Manim 片段版式（Mock 导演生成的样子）：16:9 的视频在左，标题在上方，公式与说明在右侧。
    name: "landscape_video",
    frame: 45,
    scene: wide("landscape_video", {
      elements: [
        {
          id: "clip",
          type: "video",
          props: { x: 96, y: 180, width: 1152, height: 648, src: "media://fixtures/test.mp4", fit: "contain", radius: 8 },
        },
        wideTitle("梯度下降的迭代过程"),
        {
          id: "formula",
          type: "formula",
          props: { x: 1320, y: 380, width: 504, height: 110, text: "\\theta_{t+1} = \\theta_t - \\eta\\,\\nabla J(\\theta_t)", fontSize: "formula", align: "center", valign: "middle" },
        },
        {
          id: "caption",
          type: "text",
          props: { x: 1320, y: 520, width: 504, height: 130, text: "每一步都沿着负梯度方向更新参数", fontSize: "body", align: "center", valign: "middle", color: "muted" },
        },
      ],
      animations: [
        { type: "fade_in", target: "title", start: 0, end: 0.4, easing: "ease_out" },
        { type: "fade_in", target: "formula", start: 0.2, end: 0.8, easing: "ease_out" },
        { type: "fade_in", target: "caption", start: 0.4, end: 1, easing: "ease_out" },
      ],
    }),
  },
];

// ---------------------------------------------------------------------------
// 运动基元（PRD §5.3.8）：track / morph / camera 各一个 golden，钉住逐帧求值几何。
// ---------------------------------------------------------------------------

const trackLabel = {
  id: "step_label",
  type: "text",
  props: { x: 340, y: 1500, width: 400, height: 80, text: "第 0 步", fontSize: 48, align: "center", valign: "middle", color: "accent" },
};

const trackDot = {
  id: "dot",
  type: "shape",
  props: { x: 140, y: 800, width: 120, height: 120, shape: "circle", fill: "accent" },
};

{
  const name = "motion_track";
  scenes.push({
    name,
    // t=3.0 是 track 的线性中点：标签文本「第 5 步」、圆点 x 走到一半。
    frame: 90,
    scene: base(name, {
      elements: [title("参数追踪：一步更新多个元素"), trackLabel, trackDot],
      animations: [
        {
          type: "track",
          target: "step_label",
          start: 0,
          end: 6,
          from: 0,
          to: 10,
          easing: "linear",
          driven: [
            { element: "step_label", prop: "text", format: "第 {t} 步", decimals: 0 },
            { element: "dot", prop: "x", from: 140, to: 820 },
          ],
        },
      ],
    }),
  });
}

{
  const name = "motion_morph";
  const from = {
    id: "claim_a",
    type: "text",
    props: { x: 140, y: 700, width: 500, height: 160, text: "旧的问题", fontSize: "subtitle", align: "center", valign: "middle", fill: "accent", color: "accent" },
  };
  const to = {
    id: "claim_b",
    type: "text",
    props: { x: 440, y: 980, width: 620, height: 200, text: "新的结论", fontSize: "headline", align: "center", valign: "middle", fill: "blue", color: "blue" },
  };
  scenes.push({
    name,
    // t=2.0 是 morph 的线性中点：几何走到一半、文本已切到目标、claim_b 被替代不再渲染。
    frame: 60,
    scene: base(name, {
      elements: [title("变形：问题变成结论"), from, to],
      animations: [
        { type: "morph", target: "claim_a", start: 1, end: 3, toElement: "claim_b", easing: "linear" },
      ],
    }),
  });
}

{
  const name = "motion_camera";
  scenes.push({
    name,
    // t=2.5：camera（1s→4s，线性）推到一半，视窗在全景与目标之间；字幕不受影响不在此场景。
    frame: 75,
    scene: base(name, {
      elements: [
        title("镜头：放大关键区域"),
        { id: "block_a", type: "shape", props: { x: 200, y: 500, width: 300, height: 300, shape: "rect", fill: "blue", radius: 16 } },
        { id: "block_b", type: "shape", props: { x: 620, y: 900, width: 260, height: 260, shape: "rect", fill: "accent", radius: 16 } },
        { id: "focus_label", type: "text", props: { x: 560, y: 820, width: 380, height: 60, text: "关键区域", fontSize: 44, align: "center", color: "text" } },
      ],
      animations: [
        { type: "camera", target: "camera", start: 1, end: 4, easing: "linear", view: { x: 380, y: 700, width: 540, height: 960 } },
      ],
    }),
  });
}

// 特征图组件（PRD §5.3.3~5.3.4）：0~1 网格深浅着色 + 卷积核高亮窗口 + 数值标注。
{
  const name = "feature_map";
  const values = [
    [0.05, 0.35, 0.55, 0.9, 0.2],
    [0.4, 0.75, 0.15, 0.6, 0.3],
    [0.85, 0.25, 0.5, 0.45, 0.7],
    [0.3, 0.6, 0.95, 0.1, 0.55],
    [0.65, 0.2, 0.4, 0.8, 0.35],
  ];
  scenes.push({
    name,
    frame: 60,
    scene: base(name, {
      elements: [
        title("Feature Map 与卷积核窗口"),
        {
          id: "fm_in",
          type: "feature_map",
          props: {
            x: 100,
            y: 430,
            width: 560,
            height: 560,
            values,
            focus: { row: 1, col: 1, rows: 2, cols: 2 },
            showValues: true,
            label: "输入特征图",
          },
        },
        {
          id: "fm_out",
          type: "feature_map",
          props: {
            x: 700,
            y: 470,
            width: 280,
            height: 280,
            values: [
              [0.6, 0.8],
              [0.45, 0.7],
            ],
            label: "输出",
            fill: "warm",
          },
        },
        {
          id: "caption",
          type: "text",
          props: { x: 100, y: 1060, width: 880, height: 70, text: "滑动窗口在输入上做卷积，输出更小的特征图", fontSize: 40, align: "center", color: "muted" },
        },
      ],
      animations: [
        { type: "fade_in", target: "title", start: 0, end: 0.4, easing: "ease_out" },
        { type: "draw", target: "fm_in", start: 0.2, end: 1.6 },
        { type: "draw", target: "fm_out", start: 1, end: 2 },
        { type: "fade_in", target: "caption", start: 1.6, end: 2.2, easing: "ease_out" },
      ],
    }),
  });
}

// 代码执行组件（PRD §5.3.6）：等宽逐行 + 行号 + 当前行执行高亮。
{
  const name = "code_walkthrough";
  scenes.push({
    name,
    frame: 90,
    scene: base(name, {
      elements: [
        title("梯度下降的三行代码"),
        {
          id: "gd_code",
          type: "code",
          props: {
            x: 140,
            y: 460,
            width: 800,
            height: 560,
            code: "theta = 0.0\nfor step in range(steps):\n    grad = 2 * theta - 4\n    theta = theta - lr * grad",
            line: 3,
            label: "train.py",
            fill: "inset",
          },
        },
        {
          id: "state_text",
          type: "text",
          props: { x: 140, y: 1120, width: 800, height: 90, text: "step = 2, theta = 3.20", fontSize: "subtitle", align: "center", color: "accent" },
        },
      ],
      animations: [
        { type: "fade_in", target: "title", start: 0, end: 0.4, easing: "ease_out" },
        { type: "draw", target: "gd_code", start: 0.2, end: 1.4 },
        {
          type: "track",
          target: "gd_code",
          start: 1.4,
          end: 7,
          from: 1,
          to: 4,
          easing: "linear",
          driven: [
            { element: "gd_code", prop: "line", from: 1, to: 4, decimals: 0 },
            { element: "state_text", prop: "text", format: "step = {t}", decimals: 0 },
          ],
        },
      ],
    }),
  });
}

// 梯度下降模板（PRD §5.4 / 阶段二验收版式）固化产物：track 同步注解与步数 + camera 推近再拉回。
// 产物来自 app/core/scene_templates.py::build_gradient_descent_curve({}, 1080x1920, 8)。
{
  const name = "gradient_descent_full";
  scenes.push({
    name,
    // t=4.0：迭代进行到一半——注解 θ 值在线性推进、camera 推近后的中段画面。
    frame: 120,
    scene: base(name, {
      elements: [],
      layout: {
        archetype: "curve_annotation",
        slots: {
          title: "梯度下降：沿负梯度走向谷底",
          chart: {
            points: [
          { x: -3.0, y: 9.0 },
          { x: -2.75, y: 7.5625 },
          { x: -2.5, y: 6.25 },
          { x: -2.25, y: 5.0625 },
          { x: -2.0, y: 4.0 },
          { x: -1.75, y: 3.0625 },
          { x: -1.5, y: 2.25 },
          { x: -1.25, y: 1.5625 },
          { x: -1.0, y: 1.0 },
          { x: -0.75, y: 0.5625 },
          { x: -0.5, y: 0.25 },
          { x: -0.25, y: 0.0625 },
          { x: 0.0, y: 0.0 },
          { x: 0.25, y: 0.0625 },
          { x: 0.5, y: 0.25 },
          { x: 0.75, y: 0.5625 },
          { x: 1.0, y: 1.0 },
          { x: 1.25, y: 1.5625 },
          { x: 1.5, y: 2.25 },
          { x: 1.75, y: 3.0625 },
          { x: 2.0, y: 4.0 },
          { x: 2.25, y: 5.0625 },
          { x: 2.5, y: 6.25 },
          { x: 2.75, y: 7.5625 },
          { x: 3.0, y: 9.0 }
            ],
            xMin: -3, xMax: 3, yMin: 0, yMax: 9, xLabel: "θ", yLabel: "J(θ)",
          },
          annotation: {"at": {"x": -0.004, "y": 0.0}, "text": "θ = -0.00"},
          formula: "J(\\theta) = \\theta^{2},\\quad \\theta \\leftarrow \\theta - \\eta\\,\\nabla J(\\theta)",
          caption: "学习率 η = 0.3，8 步走到谷底",
        },
      },
      animations: [
        {"type": "draw", "target": "curve", "start": 0.32, "end": 2.4},
        {"type": "fade_in", "target": "formula", "start": 2.4, "end": 3.2},
        {"type": "track", "target": "caption", "start": 2.4, "end": 6.24, "easing": "linear", "from": 1, "to": 8, "driven": [{"element": "caption", "prop": "text", "format": "θ 从 -2.4 出发，第 {t} 步（共 8 步）", "decimals": 0}]},
        {"type": "track", "target": "annotation", "start": 2.4, "end": 6.24, "easing": "linear", "from": -2.4, "to": -0.003932160000000001, "driven": [{"element": "annotation", "prop": "text", "format": "θ = {t}", "decimals": 2}]},
        {"type": "camera", "target": "camera", "start": 2.4, "end": 6.24, "easing": "ease_in_out", "view": {"x": 216.0, "y": 422.4, "width": 648.0, "height": 960.0}},
        {"type": "camera", "target": "camera", "start": 6.24, "end": 7.68, "easing": "ease_in_out", "view": {"x": 0, "y": 0, "width": 1080.0, "height": 1920.0}},
      ],
    }),
  });
}

// 自然语言生成的组件（PRD 第四阶段）：真实 LLM 生成的 iou_demo，人工评审后入库。
{
  const name = "iou_demo";
  scenes.push({
    name,
    frame: 90,
    scene: base(name, {
      elements: [
        { id: "title", type: "text", props: { x: 80, y: 220, width: 920, height: 90, text: "IoU：预测框与真实框的重叠度", fontSize: "title", fontWeight: "bold", align: "center", valign: "middle", color: "text" } },
        {
          id: "iou",
          type: "iou_demo",
          props: { x: 140, y: 480, width: 800, height: 640, predLabel: "预测框", gtLabel: "真实框" },
        },
      ],
      animations: [
        { type: "fade_in", target: "title", start: 0, end: 0.4, easing: "ease_out" },
        { type: "draw", target: "iou", start: 0.4, end: 1.6 },
      ],
    }),
  });
}
