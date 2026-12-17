import { useLayoutEffect, useRef } from "react";
import { number } from "./Status";
import { animate } from "./motion";
const started = new Set<string>();
export function Amount({
  value,
  initial,
}: {
  value: number;
  initial?: string;
}) {
  const ref = useRef<HTMLSpanElement>(null);
  const previous = useRef<number | null>(null);
  const current = number(value);
  useLayoutEffect(() => {
    const root = ref.current!;
    const prev = previous.current;
    previous.current = value;
    for (const reel of root.querySelectorAll<HTMLElement>("[data-prior]")) {
      reel.getAnimations().forEach((animation) => animation.cancel());
      delete reel.dataset.prior;
    }
    if (!animate() || prev === value) return;
    const first = !!initial && !started.has(initial);
    if (first) started.add(initial);
    if (!first && prev === null) return;
    const before = number(prev ?? 0)
      .padStart(current.length, "0")
      .slice(-current.length);
    const play = () =>
      Array.from(root.children).forEach((slot, i) => {
        const next = current[i];
        if (next === "," || (!first && before[i] === next)) return;
        const reel = slot.firstElementChild as HTMLElement;
        const digits = first
          ? Array.from({ length: 10 }, (_, j) => (Number(next) + j) % 10)
          : [before[i]];
        reel.dataset.prior = digits.join("\n");
        const animation = reel.animate(
          [
            { transform: "translateY(0)" },
            { transform: `translateY(-${digits.length}em)` },
          ],
          {
            duration: first ? 1800 : 600,
            delay: first ? 0 : i * 40,
            fill: "both",
            easing: "cubic-bezier(.22,1,.36,1)",
          },
        );
        animation.onfinish = () => {
          delete reel.dataset.prior;
          animation.cancel();
        };
      });
    if (!first || !("IntersectionObserver" in window)) {
      play();
      return;
    }
    const watcher = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) {
        watcher.disconnect();
        if (animate()) play();
      }
    });
    watcher.observe(root);
    return () => watcher.disconnect();
  }, [current, initial, value]);
  return (
    <span ref={ref} className="amount" aria-label={current}>
      {[...current].map((digit, i) => (
        <span aria-hidden key={i}>
          <span>{digit}</span>
        </span>
      ))}
    </span>
  );
}
