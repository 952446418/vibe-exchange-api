import { useEffect, useRef, useState } from "react";
import type { OrderFeed } from "../../api/client";
import { useNavigation } from "../../components/navigation";
import { time } from "../../components/Status";
import { animate, useFeedFlip } from "../../components/motion";

export function Tape({ items, limit }: { items: OrderFeed; limit: number }) {
  const { open, panel } = useNavigation();
  const ref = useRef<HTMLDivElement>(null);
  const [index, setIndex] = useState(0);
  const [paused, setPaused] = useState(false);
  const moving = items.length > limit;
  const first = items[0]?.createdAt;
  // 静态列表：新数据到达时旧行丝滑让位、新行淡入（轮播模式有自己的位移逻辑）
  useFeedFlip(ref, moving ? "" : (first ?? ""));
  useEffect(() => setIndex(0), [first]);
  useEffect(() => {
    const el = ref.current;
    if (!el || paused || panel || !moving) return;
    let frame: Animation | undefined;
    const timer = setInterval(() => {
      const rect = el.getBoundingClientRect();
      if (
        !animate() ||
        document.hidden ||
        rect.bottom < 0 ||
        rect.top > innerHeight ||
        el.matches(":hover, :focus-within")
      )
        return;
      const next = el.children[1] as HTMLElement;
      const distance =
        next.offsetTop - (el.children[0] as HTMLElement).offsetTop;
      frame = el.animate(
        [
          { transform: "translateY(0)" },
          { transform: `translateY(-${distance}px)` },
        ],
        { duration: 480, easing: "cubic-bezier(.22,1,.36,1)" },
      );
      frame.onfinish = () => setIndex((i) => (i + 1) % items.length);
    }, 5000);
    return () => {
      clearInterval(timer);
      frame?.cancel();
    };
  }, [moving, paused, panel, items.length, first]);
  const rows = moving
    ? Array.from(
        { length: limit + 1 },
        (_, i) => items[(index + i) % items.length],
      )
    : items;
  return (
    <div
      className={moving ? "tape" : ""}
      onPointerDown={() => setPaused(true)}
      onPointerLeave={() => setPaused(false)}
      onPointerUp={() => setPaused(false)}
    >
      <div className="feed" ref={ref} key={moving ? first : "list"}>
        {rows.map((item, i) => (
          <div
            key={item.workId + item.createdAt + item.nickname}
            inert={i === limit}
          >
            <b className={"avatar c" + ((i + index) % 3)}>
              {Array.from(item.nickname)[0]}
            </b>
            <div>
              <strong>{item.nickname}</strong> 成为{" "}
              <button onClick={() => open(item.workId)}>{item.title}</button>
              的股东
              <p>注资金额：***</p>
            </div>
            <small>{time(item.createdAt)}</small>
          </div>
        ))}
        {!items.length && <p>等待第一笔注资</p>}
      </div>
    </div>
  );
}
