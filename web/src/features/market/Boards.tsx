import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../../api/client";
import { Status } from "../../components/Status";
import { useNavigation } from "../../components/navigation";
import styles from "./Flow.module.css";

const boards = [
  ["main", "总榜"],
  ["investors", "慧眼榜"],
] as const;

export function Boards({ board }: { board: string }) {
  const { open } = useNavigation();
  const awards = useQuery({
    queryKey: ["awards"],
    queryFn: api.awards,
    refetchInterval: 60000,
  });
  const active = boards.some(([id]) => id === board) ? board : "main";
  if (!awards.data) return <Status query={awards} />;

  return (
    <section className={`panel ${styles.boards}`} aria-label="年度榜单">
      <div className={styles.heading}>
        <h2>年度榜单</h2>
        <small>{awards.data.published ? "正式揭晓" : "12.31 正式揭晓"}</small>
      </div>
      <nav className={styles.tabs} aria-label="榜单类型">
        {boards.map(([id, label]) => (
          <Link
            key={id}
            aria-current={id === active ? "page" : undefined}
            to={`/flow?board=${id}`}
            preventScrollReset
          >
            {label}
          </Link>
        ))}
      </nav>
      {!awards.data.published ? (
        <div className={styles.locked}>
          <span aria-hidden="true">🔒</span>
          <h3>{active === "main" ? "年度总榜" : "慧眼投资人榜"}暂未开放</h3>
          <p>榜单正在封存，12 月 31 日统一揭晓。</p>
          <div className={styles.lockedMock} aria-hidden="true">
            <i />
            <i />
            <i />
          </div>
          <small>当前不展示票数、融资金额或排名</small>
        </div>
      ) : (
        <>
          <h3>年度获奖名单</h3>
          {!awards.data.items.length && <p>获奖名单正在整理</p>}
          {awards.data.items.map((item, index) => (
            <div className={styles.entry} key={`${item.prize}-${index}`}>
              <span>{item.prize}</span>
              <b>{item.nickname}</b>
              {item.work && (
                <button onClick={() => open(item.work!.workId)}>
                  {item.work.title}
                </button>
              )}
              {item.detail && <small>{item.detail}</small>}
            </div>
          ))}
        </>
      )}
    </section>
  );
}
