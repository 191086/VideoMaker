import type { Metadata } from "next";
import type { ReactNode } from "react";
import { SettingsProvider } from "@/lib/settings";
import { THEME_BOOT } from "@/lib/theme";
import "./globals.css";

export const metadata: Metadata = {
  title: "VideoMaker",
  description: "AI 算法内容视频创作工作台",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="zh-CN" data-theme="dark">
      <body className="font-sans">
        <script dangerouslySetInnerHTML={{ __html: THEME_BOOT }} />
        <SettingsProvider>{children}</SettingsProvider>
      </body>
    </html>
  );
}
