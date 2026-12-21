import { registerRoot } from "remotion";
// KaTeX 的排版样式与字体：formula 元素（LaTeX）在成片里依赖它们。
import "katex/dist/katex.min.css";
import { RemotionRoot } from "./Root";

registerRoot(RemotionRoot);
