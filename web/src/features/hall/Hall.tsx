import { keepPreviousData, useInfiniteQuery } from "@tanstack/react-query";
import { useState, useEffect, useRef } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../../api/client";
import { useMarket } from "../market/Market";
import { WorkCard } from "../works/Work";
import { Icon } from "../../components/Icon";
import { useNavigation } from "../../components/navigation";
import { Status } from "../../components/Status";
import { Draw } from "./Draw";
import styles from "./Hall.module.css";
import { useReorder, useEdges, animate } from "../../components/motion";
import { toCategorySlug } from "../../components/navigation";

export function Hall({ home }: { home: boolean }) {
  const { filters, update, hallUrl } = useNavigation();
  const market = useMarket();
  const navigate = useNavigate();
  const [search, setSearch] = useState(filters.q ?? "");
  useEffect(() => setSearch(filters.q ?? ""), [filters.q]);
  const pending = search.trim() !== (filters.q ?? "");
  useEffect(() => {
    if (!pending) return;
    const timer = setTimeout(() => update({ q: search.trim() }), 220);
    return () => clearTimeout(timer);
  }, [pending, search, filters.category, location.hash]);
  const list = useInfiniteQuery({
    queryKey: ["works", filters],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) => api.list(filters, pageParam),
    getNextPageParam: (page) => page.nextCursor ?? undefined,
    placeholderData: keepPreviousData,
    refetchInterval: 60000,
  });
  const items = list.data?.pages.flatMap((p) => p.items) ?? [];
  const total = list.data?.pages[0].total ?? 0;
  const grid = useRef<HTMLDivElement>(null);
  useReorder(grid, items.map((w) => w.workId).join(","));
  const categories = market.data?.categories ?? [];
  const strip = useRef<HTMLDivElement>(null);
  useEdges(strip, categories.length);
  return (
    <section id="list" aria-labelledby="listing">
      <div className={`bar ${styles.marquee}`}>
        <div>
          <small aria-live="polite">
            <span className={styles.label}>LISTING HALL　/　</span>
            {list.data ? total : "—"} 件作品
          </small>
          <h2 id="listing">挂牌大厅</h2>
          <p>票数与金额暂不公开；余额投完时，至少要支持 2 件不同作品。</p>
        </div>
        <Draw
          key={JSON.stringify(filters)}
          disabled={!total || pending || list.isPlaceholderData}
        />
      </div>
      <div className="filters">
        <div ref={strip} id="categories" role="group" aria-label="作品分类">
          {["", ...categories].map((name) => {
            const selected = (filters.category ?? "") === name;
            return (
              <button
                aria-pressed={selected}
                key={name}
                className={selected ? "sel" : ""}
                onClick={(e) => {
                  update({
                    category: name ? toCategorySlug(name) : "",
                    q: search.trim(),
                  });
                  e.currentTarget.scrollIntoView({
                    block: "nearest",
                    inline: "nearest",
                  });
                }}
              >
                {name || "全部"}
              </button>
            );
          })}
        </div>
        <label className="search">
          <Icon name="search" />
          <input
            type="search"
            value={search}
            maxLength={60}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => {
              if (e.key !== "Enter" || e.nativeEvent.isComposing) return;
              const query = new URLSearchParams();
              if (filters.category)
                query.set("category", toCategorySlug(filters.category));
              if (search.trim()) query.set("q", search.trim());
              navigate("/hall?" + query, { viewTransition: home && animate() });
              e.currentTarget.blur();
            }}
            placeholder="搜索作品名或编号"
            aria-label="搜索作品名或编号"
          />
        </label>
      </div>
      {!list.data && <Status query={list} />}
      <div ref={grid} className="grid" aria-busy={pending || list.isFetching}>
        {(home ? items.slice(0, 4) : items).map((w) => (
          <WorkCard key={w.workId} work={w} />
        ))}
        {list.data && !total && (
          <div className="panel empty">
            <h3>没有匹配的作品</h3>
            <button
              onClick={() => {
                setSearch("");
                update({ category: "", q: "" });
              }}
            >
              清空搜索和筛选
            </button>
          </div>
        )}
      </div>
      {home && total > 3 && (
        <Link
          viewTransition={animate()}
          className={"line " + (total === 4 ? "wideOnly" : "")}
          to={hallUrl}
        >
          查看全部 {total} 件作品 <Icon name="go" />
        </Link>
      )}
      {!home && list.hasNextPage && (
        <button
          className="line"
          disabled={list.isFetching}
          onClick={() => list.fetchNextPage()}
        >
          {list.isFetchNextPageError
            ? "重新加载"
            : list.isFetchingNextPage
              ? "加载中…"
              : `加载更多 · 已展示 ${items.length} / ${total}`}
        </button>
      )}
    </section>
  );
}
