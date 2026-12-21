/**
 * 生成组件的静态检查（收获管线的 staging 步，PRD §5.4）：解析（不执行）LLM 生成的
 * TSX 实现，抓文本级 audit 抓不到的错误——语法之外的导出缺失、非 time 纯函数的调用、
 * 设计令牌幻觉（真实生成里出现过 color.success 这类不存在的令牌）。
 *
 * 用法：
 *   node scripts/check-generated-component.mjs <tsx 路径> <key> <ClassName>
 *
 * 输出每行一个问题（空 = 通过），exit 1 = 有问题。检查基于 AST，生成的代码不会被
 * import 或执行——执行只发生在显式 apply 之后。
 */

import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const require = createRequire(import.meta.url);
const ts = require(path.join(repoRoot, "packages/animation/node_modules/typescript"));

const [tsxPath, key, className] = process.argv.slice(2);
if (!tsxPath || !key || !className) {
  console.error("用法：node scripts/check-generated-component.mjs <tsx 路径> <key> <ClassName>");
  process.exit(1);
}

const problems = [];

// --- 1) 解析（只解析，不执行）-------------------------------------------------
const source = readFileSync(tsxPath, "utf8");
const sf = ts.createSourceFile(tsxPath, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
const diagnostics = sf.parseDiagnostics ?? [];
for (const d of diagnostics) {
  problems.push(`语法错误：${ts.flattenDiagnosticMessageText(d.messageText, " ")}`);
}

// --- 2) 导出组件本体 -----------------------------------------------------------
const exports = [];
for (const statement of sf.statements) {
  if (!ts.canHaveModifiers(statement)) continue;
  const mods = ts.getModifiers(statement) ?? [];
  if (!mods.some((m) => m.kind === ts.SyntaxKind.ExportKeyword)) continue;
  if (ts.isVariableStatement(statement)) {
    for (const decl of statement.declarationList.declarations) {
      if (ts.isIdentifier(decl.name)) exports.push(decl.name.text);
    }
  } else if ((ts.isFunctionDeclaration(statement) || ts.isClassDeclaration(statement)) && statement.name) {
    exports.push(statement.name.text);
  }
}
if (!exports.includes(className)) {
  problems.push(`必须导出组件 ${className}（export const/function），找到：${exports.join(", ") || "（无）"}`);
}

// --- 3) 禁用调用与非纯引用（渲染必须是 time 的纯函数）---------------------------
const FORBIDDEN = [
  { pattern: "Math.random", why: "随机数破坏确定性渲染（同帧两次渲染必须字节一致）" },
  { pattern: "Date.now", why: "当前时间破坏确定性渲染" },
  { pattern: "performance.now", why: "时钟破坏确定性渲染" },
  { pattern: "localStorage", why: "渲染进程不允许浏览器存储访问" },
  { pattern: "sessionStorage", why: "渲染进程不允许浏览器存储访问" },
  { pattern: "fetch(", why: "组件不做网络请求（数据来自 props）" },
  { pattern: "XMLHttpRequest", why: "组件不做网络请求（数据来自 props）" },
  { pattern: "process.", why: "渲染进程不访问 Node 接口" },
];
const walk = (node, visit) => {
  visit(node);
  ts.forEachChild(node, (child) => walk(child, visit));
};
const usedForbidden = new Set();
const hooksUsed = new Set();
const tokenChains = [];
// 允许的 hook：useId 是确定性的（同元素同 id），其余 React hook 都带状态或副作用，
// 会破坏「组件是 state.time 的纯函数」的渲染契约。
const ALLOWED_HOOKS = new Set(["useId"]);
walk(sf, (node) => {
  const text = node.getText(sf);
  for (const { pattern, why } of FORBIDDEN) {
    if (text === pattern || (text.includes(pattern) && node.getWidth(sf) < 120)) {
      usedForbidden.add(`${pattern}（${why}）`);
    }
  }
  if (
    ts.isCallExpression(node) &&
    ts.isIdentifier(node.expression) &&
    node.expression.text.startsWith("use") &&
    !ALLOWED_HOOKS.has(node.expression.text)
  ) {
    hooksUsed.add(node.expression.text);
  }
  // tokens.a.b.c 字面链：逐段核对设计令牌（幻觉令牌名在这里被抓）。
  let chain = null;
  let cursor = node;
  while (ts.isPropertyAccessExpression(cursor)) {
    chain = { name: cursor.name.text, chain };
    cursor = cursor.expression;
  }
  if (chain && ts.isIdentifier(cursor) && cursor.text === "tokens") {
    const segments = [];
    let link = chain;
    while (link) {
      // chain 由外向内构建，link.name 从「倒数第二段」到「最后一段」，push 即原始顺序。
      segments.push(link.name);
      link = link.chain;
    }
    tokenChains.push(segments);
  }
});
for (const item of usedForbidden) problems.push(`禁用引用：${item}`);
for (const hook of hooksUsed) problems.push(`React hook ${hook} 不可用：组件是 state.time 的纯函数，副作用由渲染层负责`);

// --- 4) 令牌链核对（与 tokens/design-tokens.json 对照）--------------------------
const TOKENS = JSON.parse(readFileSync(path.join(repoRoot, "packages/scene-dsl/tokens/design-tokens.json"), "utf8"));
const SKIP_KEYS = new Set(["$comment", "$comment-layouts"]);
const lookup = (obj, segment) => {
  if (obj === null || typeof obj !== "object") return undefined;
  return Object.prototype.hasOwnProperty.call(obj, segment) ? obj[segment] : undefined;
};
for (const segments of tokenChains) {
  let node = TOKENS;
  let ok = true;
  for (const segment of segments) {
    const next = lookup(node, segment);
    if (next === undefined) {
      ok = false;
      break;
    }
    node = next;
  }
  if (!ok) {
    const head = segments[0];
    const known = TOKENS[head] && !SKIP_KEYS.has(head) ? Object.keys(TOKENS[head]).slice(0, 8).join(", ") : "";
    problems.push(
      `令牌幻觉：tokens.${segments.join(".")} 不存在于 design-tokens.json${known ? `（${head} 下有：${known}…）` : ""}`,
    );
  }
}

for (const problem of problems) console.log(problem);
if (problems.length > 0) process.exit(1);
console.log(`ok ${key}（导出、纯度与令牌引用检查通过）`);
