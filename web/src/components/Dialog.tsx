import { useEffect, useRef, type ReactNode } from "react";
import { useNavigation } from "./navigation";

// 记录最近一次文件选择框唤起时间：系统文件框关闭时的 Escape
// 会连带触发 <dialog> 的取消语义，1.2 秒内忽略它，避免面板被误关。
const filePick = { at: 0 };

export function Dialog({
  title,
  children,
  sheet = false,
}: {
  title: ReactNode;
  children: ReactNode;
  sheet?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const { open, drawn } = useNavigation();
  useEffect(() => {
    const el = ref.current!;
    el.showModal();
    const stamp = (e: Event) => {
      if ((e.target as Element)?.matches?.('input[type="file"]'))
        filePick.at = Date.now();
    };
    document.addEventListener("click", stamp, true);
    return () => document.removeEventListener("click", stamp, true);
  }, []);
  return (
    <dialog
      ref={ref}
      className={"panel" + (sheet ? " sheet" : "") + (drawn ? " shuffled" : "")}
      aria-labelledby="dialogTitle"
      onCancel={(e) => {
        e.preventDefault();
        if (Date.now() - filePick.at < 1200) return;
        open("");
      }}
      onClick={(e) => {
        if (e.target !== ref.current) return;
        const r = ref.current!.getBoundingClientRect();
        if (
          e.clientX < r.left ||
          e.clientX > r.right ||
          e.clientY < r.top ||
          e.clientY > r.bottom
        )
          open("");
      }}
    >
      <button className="close" aria-label="关闭" onClick={() => open("")}>
        ×
      </button>
      <h2 id="dialogTitle">{title}</h2>
      {children}
    </dialog>
  );
}
