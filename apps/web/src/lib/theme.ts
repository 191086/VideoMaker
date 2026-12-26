export type Theme = "light" | "dark" | "system";

/** 工作区设置在 sessionStorage 中的键；设置页与主题启动脚本共用，勿各写一份。 */
export const SETTINGS_KEY = "videomaker.settings";

const DARK_QUERY = "(prefers-color-scheme: dark)";

export function isTheme(value: unknown): value is Theme {
  return value === "light" || value === "dark" || value === "system";
}

function resolveTheme(theme: Theme): "light" | "dark" {
  if (theme !== "system") return theme;
  return window.matchMedia(DARK_QUERY).matches ? "dark" : "light";
}

/** 把主题写到 <html data-theme>；"system" 时额外订阅系统偏好变化，返回取消函数。仅浏览器端调用。 */
export function applyTheme(theme: Theme): () => void {
  const root = document.documentElement;
  const update = () => root.setAttribute("data-theme", resolveTheme(theme));
  update();
  if (theme !== "system") return () => {};
  const media = window.matchMedia(DARK_QUERY);
  media.addEventListener("change", update);
  return () => media.removeEventListener("change", update);
}

/** 注入 <body> 开头：水合前先按会话存储应用主题并标记平台（data-platform，给平台差异文案用），避免首屏闪默认值。平台写入不放进 storage 的 try：存储不可用时 Mac 仍标 mac，键位文案不退回 Ctrl K。 */
export const THEME_BOOT = `(function(){document.documentElement.setAttribute("data-platform",/mac/i.test(navigator.platform||navigator.userAgent)?"mac":"other");try{var t=JSON.parse(sessionStorage.getItem("${SETTINGS_KEY}")||"null");t=t&&t.theme;if(t==="system")t=matchMedia("${DARK_QUERY}").matches?"dark":"light";if(t==="light"||t==="dark")document.documentElement.setAttribute("data-theme",t)}catch(e){}})()`;
