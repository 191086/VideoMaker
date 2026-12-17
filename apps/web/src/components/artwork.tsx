"use client";

import { useId } from "react";

export type Art = "gradient" | "attention" | "conv" | "nms";

export const artColors: Record<Art, string> = {
  gradient: "#d5fa76",
  attention: "#a896fa",
  conv: "#67dcef",
  nms: "#ffa979",
};

export const artLabels: Record<Art, string> = {
  gradient: "GRADIENT DESCENT",
  attention: "SELF-ATTENTION",
  conv: "CONVOLUTION",
  nms: "NON-MAX SUPPRESSION",
};

const ART_ORDER: Art[] = ["gradient", "attention", "conv", "nms"];

const TOPIC_KEYWORDS: [RegExp, Art][] = [
  [/梯度|下降|gradient|gd/i, "gradient"],
  [/attention|注意力|transformer|transform/i, "attention"],
  [/卷积|cnn|conv|特征图/i, "conv"],
  [/nms|非极大|抑制|检测框/i, "nms"],
];

/** 真实项目没有「模板类型」字段：先按主题关键词匹配，匹配不到就用 id 哈希稳定地选一张。 */
export function artForProject(id: string, topic: string): Art {
  for (const [pattern, art] of TOPIC_KEYWORDS) {
    if (pattern.test(topic)) return art;
  }
  const hash = [...id].reduce((acc, ch) => (acc * 31 + ch.charCodeAt(0)) >>> 0, 0);
  return ART_ORDER[hash % ART_ORDER.length];
}

/** 项目卡与 hero 区的算法插画。纯装饰性 SVG，与 SceneRenderer 渲染管线无关。 */
export function Artwork({ art, hero = false, progress = 0 }: { art: Art; hero?: boolean; progress?: number }) {
  const id = useId().replace(/[^a-zA-Z0-9-]/g, "");
  const c = artColors[art];
  const grid = `${id}-grid`;
  const fade = `${id}-fade`;
  const tone = `${id}-tone`;
  const curve = "M 31,35 C 60,52 75,142 137,147 C 191,152 217,103 244,66 C 259,46 278,38 301,44";
  const dots: [number, number][] = [
    [68, 85],
    [86, 116],
    [108, 139],
    [136, 147],
  ];
  return (
    <svg
      viewBox={hero ? "0 0 570 268" : "0 0 320 158"}
      preserveAspectRatio={hero ? "xMidYMid meet" : "xMidYMid slice"}
      className="h-full w-full"
      aria-hidden="true"
    >
      <defs>
        <pattern id={grid} width={hero ? 24 : 17} height={hero ? 24 : 17} patternUnits="userSpaceOnUse">
          <path d={hero ? "M24 0H0V24" : "M17 0H0V17"} fill="none" stroke={hero ? "#2f3438" : c} strokeOpacity={hero ? 0.75 : 0.16} />
        </pattern>
        <linearGradient id={fade}>
          <stop stopColor="#181b1e" />
          <stop offset=".25" stopColor="#191e22" stopOpacity="0" />
        </linearGradient>
        <radialGradient id={tone}>
          <stop stopColor={c} stopOpacity=".16" />
          <stop offset="1" stopColor={c} stopOpacity=".02" />
        </radialGradient>
      </defs>
      <rect width="100%" height="100%" fill={hero ? "#181b1e" : "#14171b"} />
      <rect width="100%" height="100%" fill={`url(#${tone})`} />
      <rect width="100%" height="100%" fill={`url(#${grid})`} />
      {hero ? (
        <>
          <path d="M61 206H533m-431 25V27" stroke="#485056" strokeDasharray="4 5" />
          <path d="M65 42 C121 46 146 182 260 186 C370 190 391 55 514 42" stroke="#101315" strokeWidth="8" fill="none" />
          <path d="M65 42 C121 46 146 182 260 186 C370 190 391 55 514 42" stroke={c} strokeWidth="2.5" fill="none" />
          <path d="M115 82V206m48-60v60m49-28v28m48-20v20" stroke={c} strokeOpacity=".46" strokeDasharray="3 5" />
          {[
            [115, 82],
            [163, 146],
            [212, 177],
            [260, 186],
          ].map(([x, y], i) => (
            <g key={x}>
              <circle cx={x} cy={y} r={i === 3 ? 11 : 8} fill={c} opacity=".13" />
              <circle cx={x} cy={y} r={i === 3 ? 5 : 3.6} fill={c} />
              <text x={x + 9} y={y - 9} fill={c} fontSize="12" fontFamily="monospace">
                θ{i}
              </text>
            </g>
          ))}
          <g fontFamily="monospace" fontSize="11" fill="#b3bcb9">
            <text x="116" y="34">
              J(θ)
            </text>
            <text x="520" y="223">
              θ
            </text>
            <text x="105" y="225">
              −2
            </text>
            <text x="257" y="225">
              0
            </text>
            <text x="422" y="225">
              2
            </text>
          </g>
          <rect x="323" y="105" width="200" height="39" rx="6" fill="#202627" stroke="#485544" />
          <text x="337" y="130" fill="#e1f4bb" fontSize="15" fontFamily="monospace">
            θₜ₊₁ = θₜ − η · ∇J(θₜ)
          </text>
          <rect width="100%" height="100%" fill={`url(#${fade})`} />
        </>
      ) : art === "gradient" ? (
        <>
          <path d="M28 130H299M40 19v122" stroke="#647052" opacity=".62" strokeDasharray="4 4" />
          <path d={curve} transform="translate(5 -16)" fill="none" stroke={c} strokeWidth="2" />
          {dots.map(([x, y], i) => (
            <g key={x}>
              <circle cx={x + 5} cy={y - 16} r={Math.floor(progress * 4) === i ? 9 : 6} fill={c} opacity=".2" />
              <circle cx={x + 5} cy={y - 16} r="3.1" fill={c} />
            </g>
          ))}
          <text x="187" y="121" fill={c} fontSize="13" fontFamily="monospace">
            θ ← θ − η∇J(θ)
          </text>
        </>
      ) : art === "attention" ? (
        <>
          {[0, 1, 2, 3].flatMap((i) =>
            [0, 1, 2, 3].map((j) => (
              <path
                key={`${i}-${j}`}
                d={`M${50 + i * 72} 49 C${50 + i * 72} 95 ${50 + j * 72} 63 ${50 + j * 72} 112`}
                fill="none"
                stroke={c}
                strokeWidth={i === j ? 2 : 1}
                opacity={(i + j + Math.floor(progress * 4)) % 3 === 0 ? 0.85 : 0.35}
              />
            )),
          )}
          {["Q₁", "Q₂", "Q₃", "Q₄", "K₁", "K₂", "K₃", "K₄"].map((s, i) => (
            <g key={s} transform={`translate(${29 + (i % 4) * 72},${i < 4 ? 29 : 109})`}>
              <rect width="43" height="22" rx="4" fill="#28223f" stroke={c} strokeOpacity=".75" />
              <text x="21.5" y="15" textAnchor="middle" fill="#e4dcff" fontSize="12" fontFamily="monospace">
                {s}
              </text>
            </g>
          ))}
        </>
      ) : art === "conv" ? (
        <>
          {[
            { n: 5, x: 29, y: 34, s: 17 },
            { n: 3, x: 155, y: 51, s: 17 },
            { n: 3, x: 237, y: 51, s: 17 },
          ].map(({ n, x, y, s }, k) => (
            <g key={x}>
              {Array.from({ length: n * n }, (_, i) => (
                <rect
                  key={i}
                  x={x + (i % n) * s}
                  y={y + Math.floor(i / n) * s}
                  width={s - 1}
                  height={s - 1}
                  rx="1.5"
                  stroke={c}
                  strokeOpacity=".5"
                  fill={c}
                  fillOpacity={0.08 + ((i * 7 + k * 3) % 10) * 0.063}
                />
              ))}
              <text x={x + (n * s) / 2} y={y - 10} fill="#baf3fe" textAnchor="middle" fontSize="10" fontFamily="monospace">
                {["INPUT", "KERNEL", "OUTPUT"][k]}
              </text>
            </g>
          ))}
          <rect x={29 + 17 * Math.min(2, Math.floor(progress * 3))} y="51" width="50" height="50" rx="2" fill="none" stroke="#d1f9ff" strokeWidth="2" />
          <text x="125" y="82" fill={c} fontSize="15">
            ×
          </text>
          <text x="214" y="82" fill={c} fontSize="15">
            →
          </text>
        </>
      ) : (
        <>
          <path d="M58 31H187V114H58Z" fill="#ff9865" fillOpacity=".13" stroke={c} strokeWidth="1.8" />
          <path
            d="M119 51H249V131H119Z"
            fill="#ff9865"
            fillOpacity=".13"
            stroke="#ffc5a2"
            strokeDasharray="5 3"
            strokeWidth="1.5"
            opacity={1 - progress * 0.65}
          />
          <path d="M119 51H187V114H119Z" fill="#ffa979" fillOpacity=".29" />
          <rect x="58" y="17" width="67" height="17" rx="3" fill="#ffad7f" />
          <text x="64" y="29" fill="#221814" fontFamily="monospace" fontSize="10">
            SCORE .95
          </text>
          <text x="201" y="121" fill="#ffcea9" fontSize="11" fontFamily="monospace">
            .72
          </text>
        </>
      )}
    </svg>
  );
}
