"use client";

import { useState } from "react";
import type { ElementOf } from "@videomaker/scene-dsl";
import { Button, Field, Input, NumberField, Select, Textarea, TextField, iconButton } from "@/components/ui";
import { Icon } from "@/components/icon";
import {
  formatLabels,
  formatSeries,
  formatShape,
  fromPercent,
  parseLabels,
  parseSeries,
  parseShape,
  toPercent,
} from "@/lib/element-data";

type LineChartProps = ElementOf<"line_chart">["props"];
type ImageProps = ElementOf<"image">["props"];
type MatrixProps = ElementOf<"matrix">["props"];
type Annotation = NonNullable<ImageProps["annotations"]>[number];

interface DataFieldsProps<P> {
  props: P;
  onChangeProps: (next: P) => void;
}

/**
 * 折线图的数据与坐标轴。series 一行一条，失焦后应用；写得不合法时就地提示、不提交，
 * 场景里始终是能通过校验的数据。
 */
export function LineChartFields({ props, onChangeProps }: DataFieldsProps<LineChartProps>) {
  const [seriesText, setSeriesText] = useState(() => formatSeries(props.series));
  const [seriesError, setSeriesError] = useState<string | null>(null);
  const [labelsText, setLabelsText] = useState(() => formatLabels(props.labels));
  const [labelsError, setLabelsError] = useState<string | null>(null);
  // 撤销、AI 修改等外部改动同步到输入框；本地刚编辑的草稿不被动。
  const [prevSeries, setPrevSeries] = useState(props.series);
  const [prevLabels, setPrevLabels] = useState(props.labels);
  if (prevSeries !== props.series) {
    setPrevSeries(props.series);
    setSeriesText(formatSeries(props.series));
    setSeriesError(null);
  }
  if (prevLabels !== props.labels) {
    setPrevLabels(props.labels);
    setLabelsText(formatLabels(props.labels));
    setLabelsError(null);
  }

  const applySeries = () => {
    const parsed = parseSeries(seriesText);
    if (parsed.value === undefined) {
      setSeriesError(parsed.error);
      return;
    }
    setSeriesError(null);
    onChangeProps({ ...props, series: parsed.value });
  };
  const applyLabels = () => {
    const labels = parseLabels(labelsText);
    const count = props.series[0]?.values.length ?? 0;
    if (labels.length > 0 && labels.length !== count) {
      setLabelsError(`每个数据点对应一个标签：现在有 ${count} 个数据点，写的是 ${labels.length} 个标签`);
      return;
    }
    setLabelsError(null);
    onChangeProps({ ...props, labels: labels.length > 0 ? labels : undefined });
  };

  return (
    <div className="col-span-2 rounded-lg border border-line bg-panel p-2 text-xs">
      <div className="mb-1 font-medium text-ink">折线图数据</div>
      <Field label="series" hint="一行一条：名称: 数值, 数值, …；失焦后应用">
        <Textarea
          rows={Math.min(8, Math.max(2, seriesText.split("\n").length))}
          className="mt-1 font-mono text-[11px]"
          value={seriesText}
          aria-invalid={seriesError !== null}
          onChange={(event) => setSeriesText(event.target.value)}
          onBlur={applySeries}
        />
      </Field>
      {seriesError ? <p className="text-danger">{seriesError}</p> : null}
      <Field label="类目标签" hint="逗号分隔，与数据点一一对应；失焦后应用">
        <Input className="mt-1" value={labelsText} aria-invalid={labelsError !== null} onChange={(event) => setLabelsText(event.target.value)} onBlur={applyLabels} />
      </Field>
      {labelsError ? <p className="text-danger">{labelsError}</p> : null}
      <div className="mt-2 grid grid-cols-2 gap-2">
        <NumberField label="y 轴下限" hint="留空按数据取整" step={0.1} value={props.yMin} onChange={(value) => onChangeProps({ ...props, yMin: value })} />
        <NumberField label="y 轴上限" hint="留空按数据取整" step={0.1} value={props.yMax} onChange={(value) => onChangeProps({ ...props, yMax: value })} />
        <TextField label="x 轴名" value={props.xLabel} onChange={(value) => onChangeProps({ ...props, xLabel: value })} />
        <TextField label="y 轴名" value={props.yLabel} onChange={(value) => onChangeProps({ ...props, yLabel: value })} />
        <Field label="数据点">
          <Select value={props.showPoints ? "points" : "line"} onChange={(event) => onChangeProps({ ...props, showPoints: event.target.value === "points" })}>
            <option value="points">画出数据点</option>
            <option value="line">只画折线</option>
          </Select>
        </Field>
        <Field label="线条">
          <Select value={props.smooth ? "smooth" : "straight"} onChange={(event) => onChangeProps({ ...props, smooth: event.target.value === "smooth" })}>
            <option value="straight">直线连接</option>
            <option value="smooth">平滑曲线</option>
          </Select>
        </Field>
      </div>
    </div>
  );
}

/** 张量：叠成几层来表现一个维度，形状标注写在右括号旁边。 */
export function TensorFields({ props, onChangeProps }: DataFieldsProps<MatrixProps>) {
  const [shapeText, setShapeText] = useState(() => formatShape(props.shape));
  const [shapeError, setShapeError] = useState<string | null>(null);
  const [prevShape, setPrevShape] = useState(props.shape);
  if (prevShape !== props.shape) {
    setPrevShape(props.shape);
    setShapeText(formatShape(props.shape));
    setShapeError(null);
  }
  const applyShape = () => {
    const parsed = parseShape(shapeText);
    if (parsed.value === undefined) {
      setShapeError(parsed.error);
      return;
    }
    setShapeError(null);
    onChangeProps({ ...props, shape: parsed.value.length > 0 ? parsed.value : undefined });
  };

  return (
    <div className="col-span-2 rounded-lg border border-line bg-panel p-2 text-xs">
      <div className="mb-1 font-medium text-ink">张量</div>
      <div className="grid grid-cols-2 gap-2">
        <Field label="层数" hint="叠起来表现一个维度">
          <Select value={String(props.stack ?? 1)} onChange={(event) => onChangeProps({ ...props, stack: event.target.value === "1" ? undefined : Number(event.target.value) })}>
            {[1, 2, 3, 4, 5, 6].map((layers) => (
              <option key={layers} value={layers}>
                {layers === 1 ? "1 层（平面矩阵）" : `${layers} 层`}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="形状" hint="如 2 × 3 × 4，留空不显示">
          <Input value={shapeText} aria-invalid={shapeError !== null} onChange={(event) => setShapeText(event.target.value)} onBlur={applyShape} />
        </Field>
      </div>
      {shapeError ? <p className="text-danger">{shapeError}</p> : null}
    </div>
  );
}

/** 百分比输入：存进场景的是相对图片画面的比例（0~1）。optional 时清空表示不设这一项。 */
function PercentField({
  label,
  value,
  optional = false,
  onChange,
}: {
  label: string;
  value: number | undefined;
  optional?: boolean;
  onChange: (ratio: number | undefined) => void;
}) {
  return (
    <label className="block text-muted">
      <span className="mb-1 block">{label}</span>
      <Input
        type="number"
        min={0}
        max={100}
        step={0.5}
        // 可选项没设时留空（而不是显示 0）：框宽 / 框高留空表示点标记。
        value={optional && value === undefined ? "" : toPercent(value)}
        onChange={(event) => onChange(event.target.value === "" && optional ? undefined : fromPercent(Number(event.target.value)))}
      />
    </label>
  );
}

/**
 * 图片的宽高比与图上标注。标注的位置按「图片实际显示的画面」的百分比填写：
 * 给了宽或高是标注框（左上角 + 宽高，只给一边时是正方形），都不给是以该点为中心的标记。
 */
export function ImageAnnotationFields({
  props,
  onChangeProps,
  aspectRatioOfSource,
}: DataFieldsProps<ImageProps> & { aspectRatioOfSource?: number }) {
  const annotations = props.annotations ?? [];
  const setAnnotations = (next: Annotation[]) => onChangeProps({ ...props, annotations: next.length > 0 ? next : undefined });
  const update = (index: number, patch: Partial<Annotation>) =>
    setAnnotations(annotations.map((item, i) => (i === index ? { ...item, ...patch } : item)));

  return (
    <div className="rounded-lg border border-line bg-background p-2">
      <div className="mb-1 font-medium text-ink">图上标注</div>
      <div className="grid grid-cols-2 items-end gap-2">
        <NumberField
          label="图片宽高比"
          hint="宽 ÷ 高；图不是元素框的比例时填上"
          step={0.01}
          value={props.aspectRatio}
          onChange={(value) => onChangeProps({ ...props, aspectRatio: value })}
        />
        {aspectRatioOfSource ? (
          <div className="flex min-h-11 items-center">
            <Button size="sm" variant="ghost" onClick={() => onChangeProps({ ...props, aspectRatio: aspectRatioOfSource })}>
              按素材尺寸填 {aspectRatioOfSource}
            </Button>
          </div>
        ) : null}
      </div>
      {annotations.length === 0 ? (
        <p className="mt-2 text-muted">还没有标注。标注框用来圈出图上的关键区域，可以设成讲到某一秒时才出现。</p>
      ) : null}
      {annotations.map((item, index) => (
        <div key={index} className="mt-2 rounded-md border border-line bg-panel p-2">
          <div className="mb-1.5 flex items-center justify-between">
            <span className="font-medium text-ink">标注 {index + 1}</span>
            <button type="button" className={iconButton} aria-label={`删除标注 ${index + 1}`} onClick={() => setAnnotations(annotations.filter((_, i) => i !== index))}>
              <Icon name="close" size={14} />
            </button>
          </div>
          <Input
            aria-label={`标注 ${index + 1} 的文字`}
            placeholder="说明文字"
            value={item.text}
            onChange={(event) => update(index, { text: event.target.value })}
          />
          <div className="mt-2 grid grid-cols-4 gap-1.5">
            <PercentField label="左 %" value={item.x} onChange={(value) => update(index, { x: value ?? 0 })} />
            <PercentField label="上 %" value={item.y} onChange={(value) => update(index, { y: value ?? 0 })} />
            <PercentField label="框宽 %" optional value={item.width} onChange={(value) => update(index, { width: value })} />
            <PercentField label="框高 %" optional value={item.height} onChange={(value) => update(index, { height: value })} />
          </div>
          <div className="mt-2 grid grid-cols-2 gap-1.5">
            <NumberField label="出现（秒）" hint="留空随图片出现" step={0.1} value={item.at} onChange={(value) => update(index, { at: value })} />
          </div>
        </div>
      ))}
      <button
        type="button"
        disabled={annotations.length >= 12}
        className="mt-2 rounded-md px-2 py-1 text-xs text-accent-ink hover:bg-selected disabled:opacity-40"
        onClick={() => setAnnotations([...annotations, { x: 0.5, y: 0.5, text: "标注" }])}
      >
        + 添加标注
      </button>
    </div>
  );
}
