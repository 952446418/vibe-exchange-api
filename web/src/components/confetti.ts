import { animate } from "./motion";

// 共享彩纸爆发：WAAPI 合成，仅 transform/opacity，动画完自动移除。
// host 传入打开的 dialog 时，彩纸层挂进对话框（否则会被 top-layer 背景遮住）。
const GOLD = "linear-gradient(150deg, #fff2a1, #f6ae29 62%, #a45512)";
const GREEN = "linear-gradient(#8cffe0, #0db680 52%, #115234)";

export function burst(
  x: number,
  y: number,
  count = 18,
  host?: Element | null,
) {
  if (!animate()) return;
  const layer = document.createElement("div");
  layer.setAttribute("aria-hidden", "true");
  const base = "position:absolute;pointer-events:none;overflow:hidden;inset:0;";
  if (host) {
    const box = host.getBoundingClientRect();
    layer.style.cssText = base + "z-index:2;";
    x -= box.x;
    y -= box.y;
    host.appendChild(layer);
  } else {
    layer.style.cssText =
      base + "position:fixed;z-index:80;inset:0;pointer-events:none;";
    document.body.appendChild(layer);
  }
  let longest = 0;
  for (let i = 0; i < count; i++) {
    const piece = document.createElement("i");
    const round = i % 5 === 0;
    const w = round ? 6 : 5 + Math.random() * 3;
    const h = round ? 6 : 9 + Math.random() * 7;
    piece.style.cssText = `position:absolute;left:${x}px;top:${y}px;width:${w}px;height:${h}px;border-radius:${round ? "50%" : "1px"};background:${i % 3 ? GOLD : GREEN};box-shadow:0 0 8px #f5b92e66;`;
    const angle = (Math.PI * 2 * i) / count + Math.random();
    const dist = 70 + Math.random() * 150;
    const dx = Math.cos(angle) * dist;
    const dy = Math.sin(angle) * dist * 0.7 - 70;
    const fall = 200 + Math.random() * 220;
    const spin = (Math.random() * 2 - 1) * 540;
    const duration = 900 + Math.random() * 600;
    longest = Math.max(longest, duration);
    piece.animate(
      [
        { transform: "translate(-50%,-50%)", opacity: 1 },
        {
          transform: `translate(calc(-50% + ${dx}px), calc(-50% + ${dy}px)) rotate(${spin / 2}deg)`,
          opacity: 1,
          offset: 0.55,
        },
        {
          transform: `translate(calc(-50% + ${dx * 1.15}px), calc(-50% + ${dy + fall}px)) rotate(${spin}deg)`,
          opacity: 0,
        },
      ],
      { duration, easing: "cubic-bezier(.2,.55,.35,1)", fill: "forwards" },
    );
    layer.appendChild(piece);
  }
  setTimeout(() => layer.remove(), longest + 120);
}
