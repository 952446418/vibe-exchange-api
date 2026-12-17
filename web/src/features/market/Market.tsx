import styles from "./Market.module.css";
import { Tape } from "./Tape";
import { Amount } from "../../components/Amount";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Icon } from "../../components/Icon";
import { time, Status } from "../../components/Status";
import { Link } from "react-router-dom";

export const useMarket = () =>
  useQuery({
    queryKey: ["market"],
    queryFn: api.market,
    refetchInterval: 60000,
  });
export function Market() {
  const query = useMarket();
  const data = query.data;
  if (!data) return <Status query={query} />;
  return (
    <section className="panel quick" aria-label="大盘快报">
      <div className="pulse">
        <b>
          <i /> 大盘快报
        </b>
        <small>{time(data.asOf, true)}</small>
      </div>
      <div>
        <label>挂牌作品</label>
        <strong>
          <Amount value={data.listed} initial="listed" />
        </strong>
      </div>
      <div>
        <label>榜单状态</label>
        <strong>12.31 揭晓</strong>
      </div>
      <div className="flash">
        <label>
          <Icon name="sound" /> 今日快讯
        </label>
        <span>{data.headline}</span>
      </div>
      <aside className={styles.live} aria-label="最近注资">
        <div className={styles.stream}>
          <Preview />
        </div>
        <Link viewTransition to="/flow">
          全部流水 <Icon name="go" />
        </Link>
      </aside>
    </section>
  );
}
export function useFeed(refresh = true) {
  return useQuery({
    queryKey: ["feed"],
    queryFn: api.feed,
    enabled: refresh,
    refetchInterval: refresh ? 15000 : false,
    staleTime: 10000,
  });
}
function Preview() {
  const query = useFeed();
  if (!query.data) return <Status query={query} />;
  return <Tape items={query.data.items} limit={1} />;
}
