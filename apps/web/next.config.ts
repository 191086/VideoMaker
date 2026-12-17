import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // 创作工作台是纯客户端 SPA（无 SSR/SSG 需求），关闭 Next 的缓存/预取相关特性。
  cacheComponents: false,
  // 仓库根目录已有 AGENTS.md，不让 Next 在 apps/web 下再生成一份。
  agentRules: false,
  // 关闭左下角的 Next Dev Tools 悬浮按钮，避免遮挡侧边栏底部。
  devIndicators: false,
  // 工作区内的 Scene DSL 与动画组件包以 TS 源码分发，由 Next 直接转译。
  transpilePackages: ["@videomaker/scene-dsl", "@videomaker/animation"],
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
