import { useLayoutEffect, useRef, type RefObject } from "react";
export const animate = () =>
  !matchMedia("(prefers-reduced-motion: reduce)").matches;
const ease = "cubic-bezier(.22,1,.36,1)";
type Ref = RefObject<HTMLDivElement | null>;
export function useReorder(ref: Ref, order: string) {
  const previous = useRef(new Map<HTMLElement, { x: number; y: number }>());
  useLayoutEffect(() => {
    const parent = ref.current;
    if (!parent || !animate()) return;
    const cards = Array.from(
      parent.querySelectorAll<HTMLElement>("[data-work]"),
    );
    const snapshot = () =>
      new Map(cards.map((c) => [c, { x: c.offsetLeft, y: c.offsetTop }]));
    const next = snapshot();
    for (const [card, position] of next) {
      const old = previous.current.get(card);
      if (!old) continue;
      const x = old.x - position.x,
        y = old.y - position.y;
      if (x || y)
        card.animate([{ translate: `${x}px ${y}px` }, { translate: "0 0" }], {
          duration: 500,
          easing: ease,
        });
    }
    previous.current = next;
    const observer = new ResizeObserver(() => {
      previous.current = snapshot();
    });
    observer.observe(parent);
    return () => observer.disconnect();
  }, [ref, order]);
}
export function useEdges(ref: Ref, count: number) {
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    function measure() {
      if (!el) return;
      el.style.setProperty("--left", el.scrollLeft > 1 ? "36px" : "0px");
      el.style.setProperty(
        "--right",
        el.scrollWidth - el.clientWidth - el.scrollLeft > 1 ? "36px" : "0px",
      );
    }
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    el.addEventListener("scroll", measure, { passive: true });
    return () => {
      observer.disconnect();
      el.removeEventListener("scroll", measure);
    };
  }, [ref, count]);
}
export function useFeedFlip(ref: Ref, signature: string) {
  const previous = useRef(new Map<Element, number>());
  useLayoutEffect(() => {
    const parent = ref.current;
    if (!parent || !animate()) return;
    const rows = Array.from(parent.children).filter(
      (el): el is HTMLElement => el instanceof HTMLElement,
    );
    const next = new Map(rows.map((r) => [r, r.getBoundingClientRect().top]));
    if (previous.current.size) {
      let fresh = 0;
      for (const [row, top] of next) {
        const old = previous.current.get(row);
        if (old === undefined) {
          // 新到达的行：从上方淡入落位，多行同时到达时依次错峰
          row.animate(
            [
              { opacity: 0, translate: "0 -10px" },
              { opacity: 1, translate: "0 0" },
            ],
            {
              duration: 420,
              delay: Math.min(fresh++, 5) * 70,
              easing: ease,
              fill: "backwards",
            },
          );
        } else if (old !== top) {
          // 既有行被新行推下时，从原位置平滑滑到新位置（FLIP）
          row.animate(
            [{ translate: `0 ${old - top}px` }, { translate: "0 0" }],
            { duration: 500, easing: "cubic-bezier(0.2, 0.7, 0.3, 1)" },
          );
        }
      }
    }
    previous.current = next;
  }, [ref, signature]);
}
export function useEntrance() {
  useLayoutEffect(() => {
    if (!animate() || !("IntersectionObserver" in window)) return;
    const seen = new WeakSet<Element>();
    const observer = new IntersectionObserver((entries) => {
      let i = 0;
      for (const { target, isIntersecting } of entries) {
        if (!isIntersecting) continue;
        observer.unobserve(target);
        if (!animate()) continue;
        const grouped = target.matches(".card,.row");
        const dy = matchMedia("(max-width:760px)").matches ? 10 : 18;
        target.animate(
          [
            { opacity: 0, translate: `0 ${dy}px` },
            { opacity: 1, translate: "0 0" },
          ],
          {
            duration: grouped ? 500 : 800,
            delay: grouped ? 40 * (i++ % 12) : 0,
            fill: "backwards",
            easing: ease,
          },
        );
      }
    });
    const selector = ".grid .card,[data-awards],.quick";
    const add = (el: Element) => {
      if (!seen.has(el)) {
        seen.add(el);
        observer.observe(el);
      }
    };
    const scan = (node: Element) => {
      if (node.matches(selector)) add(node);
      node.querySelectorAll(selector).forEach(add);
    };
    const root = document.getElementById("root")!;
    scan(root);
    const changes = new MutationObserver((records) =>
      records.forEach((record) => {
        record.addedNodes.forEach((n) => {
          if (n instanceof Element) scan(n);
        });
        record.removedNodes.forEach((n) => {
          if (n instanceof Element) {
            observer.unobserve(n);
            n.querySelectorAll(".card,.row,.panel").forEach((c) =>
              observer.unobserve(c),
            );
          }
        });
      }),
    );
    changes.observe(root, { childList: true, subtree: true });
    return () => {
      changes.disconnect();
      observer.disconnect();
    };
  }, []);
}
