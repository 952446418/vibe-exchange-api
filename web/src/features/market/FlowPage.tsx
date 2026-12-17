import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useNavigation } from "../../components/navigation";
import { Icon } from "../../components/Icon";
import { Status, time } from "../../components/Status";
import { useFeed } from "./Market";
import { Tape } from "./Tape";
import { Boards } from "./Boards";
import styles from "./Flow.module.css";

function LiveOrders() {
  const [limit, setLimit] = useState(12);
  const { panel } = useNavigation();
  const feed = useFeed(!panel);
  const items = feed.data?.items ?? [];
  return (
    <section className={`panel ${styles.orders}`} aria-label="实时注资">
      <div className={`pulse ${styles.heading}`}>
        <b>
          <i /> 最新注资
        </b>
        <span>最近 50 笔</span>
      </div>
      <div className={styles.stamp}>
        <span>每 15 秒更新</span>
        {items[0] && <span>最新一笔 {time(items[0].createdAt, true)}</span>}
      </div>
      {feed.isRefetchError && (
        <p role="status">
          更新失败，正在展示上次记录。
          <button onClick={() => feed.refetch()}>重试</button>
        </p>
      )}
      {feed.data ? (
        <Tape items={items.slice(0, limit)} limit={50} />
      ) : (
        <Status query={feed} />
      )}
      {items.length > limit && (
        <button
          className={`line ${styles.more}`}
          onClick={() => setLimit(limit + 12)}
        >
          查看更多注资
        </button>
      )}
    </section>
  );
}

export function FlowPage() {
  const [params] = useSearchParams();
  const { hallUrl } = useNavigation();
  const board = params.get("board");
  return (
    <div className={styles.exchange}>
      <div className={styles.banner}>
        <div>
          <small>
            {import.meta.env.DEV && !import.meta.env.VITE_API_ORIGIN
              ? "VIBE · 模拟"
              : "VIBE　/　LIVE"}
          </small>
          <h1>创投流水</h1>
          <p>看看新股东加入了哪些作品，票数与金额将在收盘后揭晓</p>
        </div>
        <Link viewTransition className="btn" to={hallUrl}>
          去投资 <Icon name="go" />
        </Link>
      </div>
      <nav className={styles.switcher} aria-label="流水与榜单">
        <Link to="/flow" aria-current={!board ? "page" : undefined}>
          动态流水
        </Link>
        <Link to="/flow?board=main" aria-current={board ? "page" : undefined}>
          锁定榜单
        </Link>
      </nav>
      <div className={styles.columns} data-board={!!board}>
        <Boards board={board ?? "main"} />
        <LiveOrders />
      </div>
    </div>
  );
}
