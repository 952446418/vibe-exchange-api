import { useEffect, useRef, useState, type CSSProperties } from "react";
import { animate } from "../../components/motion";
import styles from "./Hero.module.css";

const interval = 3 * 60 * 1000;

export function Opening() {
  const layer = useRef<HTMLDivElement>(null);
  const [round, setRound] = useState(0);
  useEffect(() => {
    let timer: number | undefined;
    function schedule() {
      window.clearInterval(timer);
      if (document.hidden) return;
      timer = window.setInterval(() => {
        const hero = layer.current;
        if (
          !hero ||
          !animate() ||
          document.hidden ||
          document.querySelector("dialog[open]")
        )
          return;
        if (hero.getBoundingClientRect().bottom > 80) setRound((r) => r + 1);
      }, interval);
    }
    schedule();
    document.addEventListener("visibilitychange", schedule);
    return () => {
      document.removeEventListener("visibilitychange", schedule);
      window.clearInterval(timer);
    };
  }, []);
  return (
    <div ref={layer} className={styles.opening} aria-hidden="true">
      <div className={styles.rain} key={round}>
        {Array.from({ length: 14 }, (_, i) => (
          <span
            className={styles.coin}
            key={i}
            style={{
              left: (i % 2 ? 72 : 2) + ((i * 11 + round * 3) % 24) + "%",
              animationDelay: ((i * 337) % 1450) + "ms",
              scale: 0.38 + (i % 4) * 0.1,
            }}
          >
            <b>V</b>
          </span>
        ))}
      </div>
      {[0, 1].map((side) => (
        <div key={side + "-" + round} className={styles.wing}>
          <span className={styles.coin}>
            <b>V</b>
          </span>
          <span className={styles.coin}>
            <b>V</b>
          </span>
          {Array.from({ length: 14 }, (_, i) => (
            <i
              key={i}
              style={
                {
                  left: 5 + ((i * 37 + side * 13) % 91) + "%",
                  "--position": 3 + ((i * 23 + side * 19) % 94) + "%",
                  rotate: ((i * 67) % 180) + "deg",
                  animationDelay: ((i * 149 + side * 120) % 950) + "ms",
                } as CSSProperties
              }
            />
          ))}
        </div>
      ))}
    </div>
  );
}
