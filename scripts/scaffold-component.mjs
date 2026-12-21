/**
 * 组件登记脚手架（PRD §5.4 收获管线的「自动登记」步）：给新元素组件在全部登记点
 * 生成最小可编译的骨架，消除手工登记导致的前后端契约漂移。
 *
 * 用法：
 *   node scripts/scaffold-component.mjs attention_map "Attention 权重矩阵：Q·K^T 的热力网格"
 *
 * 生成后要做的三件事：写 props 字段（schema.ts 与 scene.py）、替换组件占位实现、
 * 补 catalog 里的 desc/props 说明；然后跑 `node scripts/component-registry.mjs` 与
 * `pnpm --filter @videomaker/render visual -- --only=<golden>` 验证。
 * 已存在的登记会被跳过（脚本可重复执行）。
 */

import { existsSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

const [rawName, ...descParts] = process.argv.slice(2);
const name = rawName ?? "";
const desc = descParts.join(" ") || "（TODO：一句话说明这个组件给 LLM 看）";

if (!/^[a-z][a-z0-9_]*$/.test(name)) {
  console.error("用法：node scripts/scaffold-component.mjs <snake_case 名称> [一句话说明]");
  process.exit(1);
}
const className = name
  .split("_")
  .map((part) => part[0].toUpperCase() + part.slice(1))
  .join("");

function edit(relativePath, anchor) {
  const { already, find, insertion, before = false } = anchor;
  const full = path.join(repoRoot, relativePath);
  if (!existsSync(full)) {
    console.log(`  skip ${relativePath}（文件不存在）`);
    return;
  }
  const source = readFileSync(full, "utf8");
  // 幂等检查对缩进不敏感：apply 整块替换写回的登记块首行缩进取决于生成物本身
  // （strip 掉了不该 strip 的缩进的历史文件也认得出来），检查按内容匹配。
  if (source.includes(already) || source.includes(already.trim())) {
    console.log(`  skip ${relativePath}（已登记）`);
    return;
  }
  if (!source.includes(find)) {
    console.log(`  WARN ${relativePath}：找不到锚点，手工处理`);
    return;
  }
  // before：插在锚点行之前（锚点是某个块的首行时，后插会插进块内部）。
  writeFileSync(full, source.replace(find, before ? insertion + find : find + insertion));
  console.log(`  ok   ${relativePath}`);
}

/** 往 Python 集合字面量（`_CONTAINER_TYPES = {` ... `\n}`）的闭合括号前插入一个成员。 */
function insertIntoPySet(relativePath, opening, name) {
  const full = path.join(repoRoot, relativePath);
  if (!existsSync(full)) {
    console.log(`  skip ${relativePath}（文件不存在）`);
    return;
  }
  const source = readFileSync(full, "utf8");
  if (source.includes(`"${name}"`)) {
    console.log(`  skip ${relativePath}（已登记）`);
    return;
  }
  const start = source.indexOf(opening);
  const close = start < 0 ? -1 : source.indexOf("\n}", start);
  if (close < 0) {
    console.log(`  WARN ${relativePath}：找不到集合块（${opening}），手工处理`);
    return;
  }
  writeFileSync(full, source.slice(0, close) + `\n    "${name}",` + source.slice(close));
  console.log(`  ok   ${relativePath}`);
}

/** 往 TS 集合字面量（`new Set([` ... `]);`）的闭合括号前插入一个成员。 */
function insertIntoTsSet(relativePath, opening, name) {
  const full = path.join(repoRoot, relativePath);
  if (!existsSync(full)) {
    console.log(`  skip ${relativePath}（文件不存在）`);
    return;
  }
  const source = readFileSync(full, "utf8");
  if (source.includes(`"${name}"`)) {
    console.log(`  skip ${relativePath}（已登记）`);
    return;
  }
  const start = source.indexOf(opening);
  const close = start < 0 ? -1 : source.indexOf("]);", start);
  if (close < 0) {
    console.log(`  WARN ${relativePath}：找不到集合块（${opening}），手工处理`);
    return;
  }
  // 集合尾成员可能不带尾逗号（单行写法）：按前一个字符补分隔逗号。
  const body = source.slice(start + opening.length, close).replace(/\s+$/, "");
  const separator = body && !body.endsWith(",") ? ", " : "";
  writeFileSync(
    full,
    source.slice(0, start + opening.length) + body + separator + `"${name}"` + source.slice(close),
  );
  console.log(`  ok   ${relativePath}`);
}

// 1) 组件实现占位文件。
const componentPath = path.join(repoRoot, `packages/animation/src/components/${className}.tsx`);
if (existsSync(componentPath)) {
  console.log(`  skip packages/animation/src/components/${className}.tsx（已存在）`);
} else {
  writeFileSync(
    componentPath,
    `import type { ElementComponent } from "../registry";

/**
 * ${desc}（DSL type: \`${name}\`）。
 * scaffold 占位实现：替换成真实渲染。只消费 tokens（不要硬编码色值与字号），
 * 动画状态只用 state 提供 time 的纯函数结果。
 */
export const ${className}: ElementComponent<"${name}"> = ({ element, state, tokens }) => {
  const { props } = element;
  return (
    <g opacity={0.35 + Math.min(Math.max(state.draw, 0), 1) * 0.65}>
      <rect
        x={0}
        y={0}
        width={props.width}
        height={props.height}
        rx={tokens.radius.box}
        fill="none"
        stroke={tokens.color.border}
        strokeWidth={tokens.stroke.fine}
      />
      <text
        x={tokens.space.md}
        y={tokens.type.body}
        fontSize={tokens.type.body}
        fill={tokens.color.label}
        fontFamily={tokens.font.sans}
      >
        {element.id}
      </text>
    </g>
  );
};
`,
  );
  console.log("  ok   packages/animation/src/components/" + className + ".tsx");
}

// 2) 各登记点。
edit("packages/animation/src/builtins.ts", {
  already: `registerElement("${name}"`,
  find: 'import { ImageElement } from "./components/Image";',
  insertion: `\nimport { ${className} } from "./components/${className}";`,
});
edit("packages/animation/src/builtins.ts", {
  already: `registerElement("${name}"`,
  find: 'registerElement("image", ImageElement);',
  insertion: `\nregisterElement("${name}", ${className});`,
});

edit("packages/scene-dsl/src/schema.ts", {
  already: `\n  ${name}: baseProps.extend({`,
  find: "  image: baseProps.extend({",
  before: true,
  insertion: `  ${name}: baseProps.extend({
    // TODO：在这里写 props 字段（${desc}）。可选字段不要给 zod 默认值（Python 侧写 None 并靠 exclude_none 丢掉）。
  }),
`,
});
edit("packages/scene-dsl/src/schema.ts", {
  already: `type: z.literal("${name}")`,
  find: '  z.object({ id: z.string().min(1), type: z.literal("image"), props: ELEMENT_PROP_SCHEMAS.image.loose() }),',
  insertion:
    `\n  z.object({ id: z.string().min(1), type: z.literal("${name}"), props: ELEMENT_PROP_SCHEMAS.${name}.loose() }),`,
});

edit("apps/api/app/schemas/scene.py", {
  already: `class ${className}Props`,
  find: "class FeatureMapFocus(_Base):",
  before: true,
  insertion: `class ${className}Props(BoxProps):
    """${desc}。scaffold 占位：在这里写 props 字段（camelCase 别名与 TS 侧一致）。"""

    label: str | None = None


`,
});
edit("apps/api/app/schemas/scene.py", {
  already: `"${name}": ${className}Props,`,
  find: '    "feature_map": FeatureMapProps,',
  insertion: `\n    "${name}": ${className}Props,`,
});

edit("apps/api/app/services/catalog.py", {
  already: `    "${name}": {`,
  find: '    "feature_map": {',
  before: true,
  insertion: `    "${name}": {
        "desc": "${desc}",
        "props": "TODO：列出可编辑的 props 与取值",
    },
`,
});

for (const [relativePath, old, replacement] of [
  [
    "apps/api/app/services/prompts.py",
    "code, image, video。",
    `code, ${name}, image, video。`,
  ],
  // 清单被格式化拆行时第一处锚点可能失配：兜底再试「video。」在行内的形态。
  [
    "apps/api/app/services/prompts.py",
    "image, video。",
    `${name}, image, video。`,
  ],
]) {
  const full = path.join(repoRoot, relativePath);
  if (!existsSync(full)) {
    console.log(`  skip ${relativePath}（文件不存在）`);
    continue;
  }
  const source = readFileSync(full, "utf8");
  if (source.includes(old)) {
    // 清单在文件里出现多处（两段提示词各一份），全部替换。
    writeFileSync(full, source.replaceAll(old, replacement));
    console.log(`  ok   ${relativePath}`);
  } else if (source.includes(name)) {
    console.log(`  skip ${relativePath}（已登记）`);
  } else {
    console.log(`  WARN ${relativePath}：找不到清单锚点，手工处理`);
  }
}

// 布局 lint 的容器集合：集合内容随登记增长（"code" 后面还有别的成员），字面锚点
// 会漂移——按集合块的闭合括号定位插入，新类型在 audit 眼里进容器集合即可。
insertIntoPySet("apps/api/app/services/layouts.py", "_CONTAINER_TYPES = {", name);
insertIntoTsSet("packages/animation/src/layouts.ts", "const CONTAINER_TYPES = new Set([", name);

console.log(
  `\n骨架完成。接下来：\n  1. 写 props 字段与渲染实现（TODO 标记处）\n  2. pnpm typecheck && pnpm --filter @videomaker/api check\n  3. node scripts/component-registry.mjs ${name}\n  4. 加 golden 场景并 pnpm --filter @videomaker/render visual -- --only=<name> --update`,
);
