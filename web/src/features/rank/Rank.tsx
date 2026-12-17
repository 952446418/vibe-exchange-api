import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Status, time } from "../../components/Status";
import { Icon } from "../../components/Icon";
import { useNavigation } from "../../components/navigation";
import styles from "./Rank.module.css";

const tabs = [
  ["main", "年度总榜"],
  ["investors", "慧眼榜"],
] as const;

/** 榜单：投票期看名次，12/28 锁仓后封存，12/31 放榜。 */
export function RankPage() {
  const [tab, setTab] = useState<(typeof tabs)[number][0]>("main");
  const { open, hallUrl } = useNavigation();
  const rankings = useQuery({
    queryKey: ["rankings", tab],
    queryFn: api.rankings,
    refetchInterval: 60000,
  });
  const data = rankings.data;

  return (
    <div className={styles.rank}>
      <div className={styles.banner}>
        <div>
          <small>VIBE　/　RANKING</small>
          <h1>年度榜单</h1>
          <p>票数只用于排名，不公开金额；12 月 28 日锁仓，31 日放榜</p>
        </div>
        <Link viewTransition className="btn" to={hallUrl}>
          去投票 <Icon name="go" />
        </Link>
      </div>

      <nav className={styles.tabs} aria-label="榜单类型">
        {tabs.map(([id, label]) => (
          <button
            key={id}
            aria-current={tab === id ? "page" : undefined}
            onClick={() => setTab(id)}
          >
            {label}
          </button>
        ))}
        <Link to="/flow">创投流水</Link>
      </nav>

      {!data ? (
        <Status query={rankings} />
      ) : data.hidden ? (
        <section className={`panel ${styles.locked}`} aria-label="榜单封存">
          <span aria-hidden="true">🔒</span>
          <h2>榜单已封存</h2>
          <p>12 月 28 日起停止改投，排名冻结，12 月 31 日统一揭晓。</p>
          <small>锁仓期内仍可给还没投过的作品投票</small>
        </section>
      ) : tab === "main" ? (
        <section className={`panel ${styles.board}`} aria-label="年度总榜">
          <div className={styles.heading}>
            <h2>作品票数榜</h2>
            <small>更新于 {time(data.asOf, true)}</small>
          </div>
          {!data.items.length ? (
            <p className={styles.hint}>还没有作品上榜，去大厅投出第一票。</p>
          ) : (
            <ol>
              {data.items.map((row) => (
                <li key={row.workId}>
                  <em data-rank={row.rank}>{row.rank}</em>
                  <button onClick={() => open(row.workId)}>
                    <b>{row.title}</b>
                    <small>
                      {row.number}
                      {row.author ? ` · ${row.author}` : ""}
                      {row.category ? ` · ${row.category}` : ""}
                    </small>
                  </button>
                  <span>{row.votes == null ? "—" : `${row.votes} 票`}</span>
                </li>
              ))}
            </ol>
          )}
        </section>
      ) : (
        <section className={`panel ${styles.board}`} aria-label="慧眼投资人榜">
          <div className={styles.heading}>
            <h2>慧眼投资人</h2>
            <small>按命中作品的有效票加权</small>
          </div>
          {!data.investors.length ? (
            <p className={styles.hint}>还没有投资人上榜。</p>
          ) : (
            <ol>
              {data.investors.map((row) => (
                <li key={row.accountId ?? row.rank}>
                  <em data-rank={row.rank}>{row.rank}</em>
                  <button disabled>
                    <b>{row.nickname}</b>
                    <small>
                      投了 {row.investedWorks ?? "—"} 件
                      {row.balance != null ? ` · 余 ${row.balance} 票` : ""}
                    </small>
                  </button>
                  <span>{row.score}</span>
                </li>
              ))}
            </ol>
          )}
        </section>
      )}

      {data && !data.hidden && !!data.reviews.length && (
        <section className={`panel ${styles.reviews}`} aria-label="最新评语">
          <div className={styles.heading}>
            <h2>投资人在说</h2>
            <small>投票必带 8 字以上评语</small>
          </div>
          <ul>
            {data.reviews.slice(0, 8).map((row, index) => (
              <li key={`${row.workId}-${index}`}>
                <p>{row.comment}</p>
                <small>
                  {row.nickname} · 投给 {row.number} {row.title} ·{" "}
                  {time(row.createdAt, true)}
                </small>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
