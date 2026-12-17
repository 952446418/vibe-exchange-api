import { useEffect } from "react";
import { animate } from "../../components/motion";
import { burst } from "../../components/confetti";
import { playBell } from "../../components/sound";

const KEY = "vibe-ceremony";

function seen() {
  try {
    return localStorage.getItem(KEY) === "1";
  } catch {
    return true;
  }
}

/** 首次进入自然敲响开市钟：纸屑落下、钟声响起，不设任何交互门槛。
 * 声音受自动播放策略约束——冷启动直达时顺延到首次触碰页面再响。 */
export function Ceremony() {
  useEffect(() => {
    const force = new URLSearchParams(location.search).has("ceremony");
    if (!force && seen()) return;
    if (!animate() || document.hidden) return;
    if (!force) {
      try {
        localStorage.setItem(KEY, "1");
      } catch {
        // 忽略存储失败，仅影响跨会话记忆
      }
    }
    const timer = window.setTimeout(() => {
      const cx = window.innerWidth / 2;
      const cy = window.innerHeight * 0.32;
      burst(cx, cy, 24);
      window.setTimeout(() => burst(cx, cy - 70, 16), 300);
    }, 500);

    let done = false;
    const ring = async () => {
      if (done || (await playBell())) {
        done = true;
        cleanup();
      }
    };
    const onFirst = () => void ring();
    document.addEventListener("pointerdown", onFirst);
    document.addEventListener("keydown", onFirst);
    function cleanup() {
      document.removeEventListener("pointerdown", onFirst);
      document.removeEventListener("keydown", onFirst);
    }
    void ring();
    return () => {
      window.clearTimeout(timer);
      cleanup();
    };
  }, []);
  return null;
}
