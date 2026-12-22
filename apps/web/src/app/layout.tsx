import type { Metadata } from "next";
import type { ReactNode } from "react";
import { SettingsProvider } from "@/lib/settings";
import { THEME_BOOT } from "@/lib/theme";
// KaTeX 的排版样式与字体：画布预览里的 LaTeX 公式依赖它们，与 Remotion 成片同源。
import "katex/dist/katex.min.css";
import "./globals.css";

export const metadata: Metadata = {
  title: "VideoMaker",
  description: "AI 算法内容视频创作工作台",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  // THEME_BOOT 会在水合前改写 html 的 data-theme / data-platform：属性级差异是预期行为，suppress 掉告警。
  return (
    <html lang="zh-CN" data-theme="dark" suppressHydrationWarning>
      <body className="font-sans">
        <script dangerouslySetInnerHTML={{ __html: THEME_BOOT }} />
        <SettingsProvider>{children}</SettingsProvider>
      </body>
    </html>
  );
}
