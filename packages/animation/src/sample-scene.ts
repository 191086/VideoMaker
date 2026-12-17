import { sceneSchema, type Scene, type SceneInput } from "@videomaker/scene-dsl";

/** 「梯度下降」示例场景，覆盖第一阶段的主要组件与动画类型，用于开发期验证预览与渲染链路。 */
const rawScene: SceneInput = {
  dsl_version: "1.0",
  scene_id: "scene_001",
  title: "梯度下降：沿损失曲面下山",
  duration: 10,
  canvas: {
    width: 1080,
    height: 1920,
    background: "#101827",
  },
  elements: [
    {
      id: "title",
      type: "text",
      props: { x: 80, y: 240, width: 920, height: 90, text: "梯度下降 Gradient Descent", fontSize: 64, fontWeight: "bold" },
    },
    {
      id: "formula",
      type: "formula",
      props: { x: 80, y: 1380, width: 920, height: 90, text: "θ ← θ − η · ∇J(θ)", fontSize: 56 },
    },
    {
      id: "theta_value",
      type: "formula",
      props: { x: 80, y: 1470, width: 920, height: 70, text: "θ = 4.0", fontSize: 48, color: "#34D399" },
    },
    {
      id: "axes",
      type: "coordinate_system",
      props: { x: 120, y: 380, width: 840, height: 900, xMin: -5, xMax: 5, yMin: 0, yMax: 16, xLabel: "θ", yLabel: "J(θ)" },
    },
    {
      id: "loss_curve",
      type: "function_curve",
      props: {
        x: 120,
        y: 380,
        width: 840,
        height: 900,
        xMin: -5,
        xMax: 5,
        yMin: 0,
        yMax: 16,
        points: [
          { x: -5, y: 15.6 },
          { x: -4, y: 9.8 },
          { x: -3, y: 5.6 },
          { x: -2, y: 2.9 },
          { x: -1, y: 1.2 },
          { x: 0, y: 0.4 },
          { x: 1, y: 1.2 },
          { x: 2, y: 2.9 },
          { x: 3, y: 5.6 },
          { x: 4, y: 9.8 },
          { x: 5, y: 15.6 },
        ],
        smooth: true,
        areaFill: true,
        stroke: "#34D399",
      },
    },
    {
      id: "point",
      type: "shape",
      props: { x: 880, y: 450, width: 36, height: 36, shape: "circle", fill: "#F59E0B", stroke: "#FBBF24", strokeWidth: 3 },
    },
    {
      id: "minimum_arrow",
      type: "arrow",
      props: { x: 540, y: 1320, x1: 540, y1: 1320, x2: 540, y2: 1260, stroke: "#94A3B8", strokeWidth: 4, label: "最小值" },
    },
  ],
  animations: [
    { type: "fade_in", target: "title", start: 0, end: 0.6, easing: "ease_out" },
    { type: "draw", target: "axes", start: 0.3, end: 1.2, easing: "ease_out" },
    { type: "draw", target: "loss_curve", start: 1.0, end: 3.0, easing: "ease_in_out" },
    { type: "fade_in", target: "point", start: 2.6, end: 3.0, easing: "ease_out" },
    { type: "move", target: "point", start: 3.0, end: 4.2, to: { x: 700, y: 760 }, easing: "ease_in_out" },
    { type: "move", target: "point", start: 4.2, end: 5.4, to: { x: 590, y: 1010 }, easing: "ease_in_out" },
    { type: "move", target: "point", start: 5.4, end: 6.6, to: { x: 530, y: 1190 }, easing: "ease_in_out" },
    {
      type: "text_change",
      target: "theta_value",
      start: 0,
      end: 6.6,
      steps: [
        { time: 3.0, text: "θ₀ = 4.0" },
        { time: 4.2, text: "θ₁ = 2.6" },
        { time: 5.4, text: "θ₂ = 1.1" },
        { time: 6.6, text: "θ₃ ≈ 0.2  → 收敛" },
      ],
    },
    { type: "fade_in", target: "formula", start: 1.2, end: 2.0, easing: "ease_out" },
    { type: "fade_in", target: "theta_value", start: 2.0, end: 2.6, easing: "ease_out" },
    { type: "fade_in", target: "minimum_arrow", start: 6.6, end: 7.2, easing: "ease_out" },
    { type: "highlight", target: "point", start: 6.8, end: 8.0 },
  ],
  transition: { type: "fade", duration: 0.5 },
  narration_ref: "shot_001",
};

export const sampleScene: Scene = sceneSchema.parse(rawScene);
