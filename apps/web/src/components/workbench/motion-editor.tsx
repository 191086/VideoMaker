"use client";

import type { SceneAnimation, Scene } from "@videomaker/scene-dsl";
import { Button, Field, Input, NumberField, TextField } from "../ui";

/**
 * 复杂动画的局部编辑（PRD §12 第二阶段·工作台）：场景级运动基元（camera / track /
 * morph）的结构化参数面板。这些基元不属于单个元素，元素页签的动画 JSON 看不到
 * camera；这里按类型给表单字段，改动走 mutateScene 的校验通道（非法值不会落库）。
 * 元素级动画（move / fade_in / …）仍留在元素页签的 JSON 编辑器里。
 */

const TYPE_LABEL: Record<string, string> = {
  camera: "镜头",
  track: "参数追踪",
  morph: "变形",
};

const MOTION_TYPES = new Set(["camera", "track", "morph"]);

function isMotion(anim: SceneAnimation): boolean {
  return MOTION_TYPES.has(anim.type);
}

export function MotionEditor({ scene, onChange }: { scene: Scene; onChange: (animations: unknown[]) => void }) {
  const motion = scene.animations.filter(isMotion);
  if (motion.length === 0) {
    return (
      <p className="mt-2 text-xs text-muted">
        场景里没有镜头 / 参数追踪 / 变形动画。元素级动画在上方「动画 · JSON」里编辑。
      </p>
    );
  }

  const replace = (original: SceneAnimation, next: SceneAnimation) => {
    onChange(
      scene.animations.map((anim) => (anim === original ? next : anim)),
    );
  };
  const remove = (original: SceneAnimation) => {
    onChange(scene.animations.filter((anim) => anim !== original));
  };

  return (
    <div className="mt-2 space-y-3">
      {motion.map((anim, index) => (
        <div key={`${anim.type}-${anim.target}-${index}`} className="rounded-lg border border-line bg-panel p-2">
          <div className="flex items-center justify-between">
            <div className="text-xs font-medium text-ink">
              {TYPE_LABEL[anim.type] ?? anim.type} · {anim.target} · {anim.start}s ~ {anim.end}s
            </div>
            <Button size="sm" variant="ghost" onClick={() => remove(anim)} title="删除这条动画">
              ✕
            </Button>
          </div>
          {anim.type === "camera" ? (
            <div className="mt-2 grid grid-cols-2 gap-2">
              <NumberField
                label="视窗 x"
                value={anim.view.x}
                step={10}
                onChange={(v) => replace(anim, { ...anim, view: { ...anim.view, x: v ?? 0 } } as typeof anim)}
              />
              <NumberField
                label="视窗 y"
                value={anim.view.y}
                step={10}
                onChange={(v) => replace(anim, { ...anim, view: { ...anim.view, y: v ?? 0 } } as typeof anim)}
              />
              <NumberField
                label="视窗宽"
                value={anim.view.width}
                step={10}
                onChange={(v) => replace(anim, { ...anim, view: { ...anim.view, width: v ?? anim.view.width } } as typeof anim)}
              />
              <NumberField
                label="视窗高"
                value={anim.view.height}
                step={10}
                onChange={(v) => replace(anim, { ...anim, view: { ...anim.view, height: v ?? anim.view.height } } as typeof anim)}
              />
            </div>
          ) : null}
          {anim.type === "morph" ? (
            <div className="mt-2">
              <TextField label="变形目标元素 id" value={anim.toElement} onChange={(v) => replace(anim, { ...anim, toElement: v ?? "" })} />
            </div>
          ) : null}
          {anim.type === "track" ? (
            <div className="mt-2 space-y-2">
              <div className="grid grid-cols-2 gap-2">
                <NumberField label="参数起点" value={anim.from} onChange={(v) => replace(anim, { ...anim, from: v ?? 0 })} />
                <NumberField label="参数终点" value={anim.to} onChange={(v) => replace(anim, { ...anim, to: v ?? 0 })} />
              </div>
              {anim.driven.map((driven, drivenIndex) => (
                <div key={drivenIndex} className="rounded border border-line p-2">
                  <div className="grid grid-cols-2 gap-2">
                    <Field label="元素 id">
                      <Input
                        value={driven.element}
                        onChange={(e) => {
                          const drivenNext = { ...driven, element: e.target.value };
                          replace(anim, { ...anim, driven: anim.driven.map((d, i) => (i === drivenIndex ? drivenNext : d)) });
                        }}
                      />
                    </Field>
                    <Field label="属性">
                      <Input
                        value={driven.prop}
                        onChange={(e) => {
                          const drivenNext = { ...driven, prop: e.target.value };
                          replace(anim, { ...anim, driven: anim.driven.map((d, i) => (i === drivenIndex ? drivenNext : d)) });
                        }}
                      />
                    </Field>
                    {driven.format !== undefined ? (
                      <div className="col-span-2">
                        <Field label="文本模板（{t} 为参数）">
                          <Input
                            value={driven.format}
                            onChange={(e) => {
                              const drivenNext = { ...driven, format: e.target.value || undefined };
                              replace(anim, { ...anim, driven: anim.driven.map((d, i) => (i === drivenIndex ? drivenNext : d)) });
                            }}
                          />
                        </Field>
                      </div>
                    ) : (
                      <>
                        <NumberField
                          label="属性起点"
                          value={driven.from}
                          onChange={(v) => {
                            const drivenNext = { ...driven, from: v };
                            replace(anim, { ...anim, driven: anim.driven.map((d, i) => (i === drivenIndex ? drivenNext : d)) });
                          }}
                        />
                        <NumberField
                          label="属性终点"
                          value={driven.to}
                          onChange={(v) => {
                            const drivenNext = { ...driven, to: v };
                            replace(anim, { ...anim, driven: anim.driven.map((d, i) => (i === drivenIndex ? drivenNext : d)) });
                          }}
                        />
                      </>
                    )}
                  </div>
                </div>
              ))}
            </div>
          ) : null}
        </div>
      ))}
    </div>
  );
}
