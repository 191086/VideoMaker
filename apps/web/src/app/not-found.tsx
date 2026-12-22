import Link from "next/link";
import { Icon } from "@/components/icon";

/** 未定制前是 Next 默认的英文 404：中文说明 + 回工作台的出口，与全局暗色一致（主题由 layout 注入）。 */
export default function NotFound() {
  return (
    <main className="grid min-h-screen place-items-center px-6">
      <div className="text-center">
        <p className="font-display text-5xl font-bold tracking-tight text-ink">404</p>
        <p className="mt-3 text-sm leading-relaxed text-muted">这个页面不存在，或者已经被移动了。</p>
        <Link
          href="/"
          className="mt-6 inline-flex min-h-11 items-center gap-2 rounded-lg border border-line bg-panel px-4 text-sm font-medium text-ink transition-colors hover:bg-hover"
        >
          <Icon name="back" size={15} />
          返回工作台
        </Link>
      </div>
    </main>
  );
}
