"use client";

import { useEffect, useId, useRef } from "react";
import type { ReactNode } from "react";
import { iconButton } from "./ui";
import { Icon } from "./icon";

interface ModalProps {
  title: string;
  children: ReactNode;
  close: () => void;
}

/** 基于 native dialog 的弹窗，Esc / 点击遮罩关闭。 */
export function Modal({ title, children, close }: ModalProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();

  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => {
      dialog?.close();
    };
  }, []);

  return (
    <dialog
      ref={ref}
      aria-labelledby={id}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) close();
      }}
      className="m-auto max-h-[88dvh] w-[min(92vw,540px)] overflow-y-auto rounded-2xl border border-line bg-panel text-ink shadow-2xl backdrop:bg-black/70"
    >
      <div className="p-6">
        <div className="mb-4 flex items-center justify-between gap-3">
          <h2 id={id} className="text-xl font-bold">
            {title}
          </h2>
          <button type="button" className={iconButton} aria-label="关闭" onClick={close}>
            <Icon name="close" />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}
