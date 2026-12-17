import { useEffect, useState } from "react";
import { animate } from "./motion";
export function Scramble({ text }: { text: string }) {
  const [display, set] = useState(text);
  useEffect(() => {
    if (!animate()) return;
    const start = performance.now();
    const duration = matchMedia("(max-width:760px)").matches ? 800 : 900;
    const chars = Array.from(text);
    const timer = setInterval(() => {
      const t = (performance.now() - start) / duration;
      if (t >= 1 || !animate()) {
        clearInterval(timer);
        set(text);
        return;
      }
      set(
        chars
          .map((c, i) =>
            i < Math.floor(t * chars.length)
              ? c
              : "VIBE0123456789"[Math.floor(Math.random() * 14)],
          )
          .join(""),
      );
    }, 60);
    return () => clearInterval(timer);
  }, [text]);
  return <span aria-label={text}>{display}</span>;
}
