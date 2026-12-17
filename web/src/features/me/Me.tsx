import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, authSession, type MyWork } from "../../api/client";
import { bindWithTicket, loginWithTicket, requestTicket } from "../../api/linkgen";
import { Amount } from "../../components/Amount";
import { Status } from "../../components/Status";
import { Icon } from "../../components/Icon";
import { useAuth, signIn } from "../../components/auth";
import { useNavigation } from "../../components/navigation";
import styles from "./Me.module.css";

/** 我的：票、投出去的钱、分享领票、邀请码。活动里用户真正会回来刷的就是这一页。 */
export function MePage() {
  const { signedIn, nickname } = useAuth();
  const cache = useQueryClient();
  const { open } = useNavigation();
  const [entering, setEntering] = useState(false);
  const [enterError, setEnterError] = useState("");
  const [copied, setCopied] = useState("");
  const [shareResult, setShareResult] = useState("");
  const [linkgen, setLinkgen] = useState<"idle" | "busy">("idle");
  const [linkgenNote, setLinkgenNote] = useState("");

  const wallet = useQuery({
    queryKey: ["wallet"],
    queryFn: api.wallet,
    enabled: signedIn,
    retry: false,
  });
  const report = useQuery({
    queryKey: ["investorReport"],
    queryFn: api.investorReport,
    enabled: signedIn,
    retry: false,
  });
  const market = useQuery({
    queryKey: ["market"],
    queryFn: api.market,
    enabled: signedIn,
    retry: false,
  });
  const works = useQuery({
    queryKey: ["works", "me"],
    queryFn: () => api.list({}, undefined),
  });
  const ledger = useQuery({
    queryKey: ["walletLedger"],
    queryFn: api.walletLedger,
    enabled: signedIn,
    retry: false,
  });
  const mine = useQuery({
    queryKey: ["myWorks"],
    queryFn: api.myWorks,
    enabled: signedIn,
    retry: false,
  });

  // 开盘前和锁仓后后端都不发钞，这里直接把入口说明白，别让人点出一个 409
  const phase = market.data?.phase;
  const shareOpen = !phase || phase === "voting";
  const intent = useMutation({ mutationFn: () => api.shareIntent() });
  const claim = useMutation({
    mutationFn: (shareId: string) => api.shareClaim(shareId),
    onSuccess: (data) => {
      setShareResult(
        data.granted
          ? `已入账 ${data.granted} 张（今日第 ${data.todayGranted}/${data.dailyLimit} 次）`
          : `今日 ${data.dailyLimit} 次已领完，明天再来`,
      );
      for (const key of [["wallet"], ["investorReport"]])
        void cache.invalidateQueries({ queryKey: key });
    },
    onError: (e: Error) => setShareResult(e.message),
  });

  async function enter() {
    if (entering) return;
    setEntering(true);
    setEnterError("");
    try {
      const s = await authSession();
      signIn(s.token, s.nickname, s.userId);
      for (const key of [["wallet"], ["investorReport"]])
        void cache.invalidateQueries({ queryKey: key });
    } catch (e) {
      setEnterError(e instanceof Error ? e.message : "进入失败，请稍后重试");
    } finally {
      setEntering(false);
    }
  }

  /**
   * 主站统一登录：点的时候才去要票。
   *
   * 未登录 → /auth/sso（首次自动开号）；已登录 → /auth/bind（把主站身份绑到当前账号，
   * 同主站的旧号自动合并）。主站没开通票就提示一句，再用活动内一键进入兜底。
   */
  async function enterWithLinkgen() {
    if (linkgen === "busy") return;
    setLinkgen("busy");
    setLinkgenNote("");
    try {
      const ticket = await requestTicket();
      const token = localStorage.getItem("vibe-token") ?? "";
      const session = token
        ? await bindWithTicket(ticket, token)
        : await loginWithTicket(ticket);
      signIn(session.token, session.nickname, session.userId);
      for (const key of [["wallet"], ["investorReport"]])
        void cache.invalidateQueries({ queryKey: key });
      setLinkgenNote(`已用主站账号进入：${session.nickname}`);
    } catch (e) {
      setLinkgenNote(e instanceof Error ? e.message : "主站登录失败，可以先用活动内账号进入");
    } finally {
      setLinkgen("idle");
    }
  }

  async function copy(text: string, tag: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(tag);
      setTimeout(() => setCopied(""), 2000);
    } catch {
      setCopied("复制失败，请手动选中");
    }
  }

  if (!signedIn)
    return (
      <div className={styles.me}>
        <div className={styles.banner}>
          <div>
            <small>VIBE　/　MY PAGE</small>
            <h1>我的投资</h1>
            <p>领 3 张百元大钞，投给你看好的作品</p>
          </div>
        </div>
        <section className="panel" aria-label="登录">
          <h2>先进入活动</h2>
          <p className={styles.hint}>
            每个账号开局 3 张 × 100 票，同一件作品只能投一次，12 月 28 日锁仓。
          </p>
          <button className="btn" disabled={entering} onClick={enter}>
            {entering ? "进入中…" : "一键进入领币"}
          </button>
          <button
            className="btn alt"
            disabled={linkgen === "busy"}
            onClick={() => void enterWithLinkgen()}
          >
            {linkgen === "busy" ? "正在连主站…" : "用 LinkGen 主站账号进入"}
          </button>
          {enterError && <p className={styles.error}>{enterError}</p>}
          {linkgenNote && <p className={styles.hint}>{linkgenNote}</p>}
          <p className={styles.hint}>
            两条路等价：主站账号和活动内账号都能拿 3 张百元大钞，票和持仓各自独立结算前会合并。
          </p>
        </section>
      </div>
    );

  const holdings = wallet.data?.holdings ?? [];
  const titles = new Map(
    (works.data?.items ?? []).map((work) => [work.workId, work]),
  );

  return (
    <div className={styles.me}>
      <div className={styles.banner}>
        <div>
          <small>VIBE　/　MY PAGE</small>
          <h1>{nickname} 的投资</h1>
          <p>票只在本活动有效，12 月 31 日按榜单结算</p>
        </div>
        <Link viewTransition className="btn" to="/hall">
          去挂牌大厅 <Icon name="go" />
        </Link>
      </div>

      {!wallet.data ? (
        <Status query={wallet} />
      ) : (
        <>
          <section className={`panel ${styles.stats}`} aria-label="账户概况">
            <div>
              <label>可用票</label>
              <strong>
                <Amount value={wallet.data.balance} initial="balance" />
              </strong>
              <small>{wallet.data.balance / 100} 张</small>
            </div>
            <div>
              <label>已投作品</label>
              <strong>
                <Amount value={wallet.data.investedWorks} initial="invested" />
              </strong>
              <small>件</small>
            </div>
            <div>
              <label>剩余改投</label>
              <strong>
                {wallet.data.reallocationLimit - wallet.data.reallocationsUsed}
              </strong>
              <small>次 / 上限 {wallet.data.reallocationLimit}</small>
            </div>
          </section>

          <section className="panel" aria-label="主站账号">
            <div className={styles.heading}>
              <h2>LinkGen 主站账号</h2>
              <small>可选，绑定后主站身份下的旧号会自动合并</small>
            </div>
            <p className={styles.hint}>
              绑的是主站签名的身份票据，不是浏览器里的昵称；合并只迁移持仓和记录，票不会翻倍。
            </p>
            <button
              className="btn alt"
              disabled={linkgen === "busy"}
              onClick={() => void enterWithLinkgen()}
            >
              {linkgen === "busy" ? "正在连主站…" : "绑定主站账号"}
            </button>
            {linkgenNote && <p className={styles.hint}>{linkgenNote}</p>}
          </section>

          <section className={`panel ${styles.share}`} aria-label="分享领票">
            <div className={styles.heading}>
              <h2>分享得票</h2>
              <small>每日最多 3 张，每张 100 票</small>
            </div>
            <p className={styles.hint}>
              把作品推荐给朋友，朋友点开你的链接就算一次有效分享，当天最多领 3 次。
            </p>
            {!shareOpen && (
              <p className={styles.hint}>
                {phase === "before_open"
                  ? "活动 12 月 21 日开盘后才能分享领票。"
                  : "已封榜锁仓，不能再领票。"}
              </p>
            )}
            <div className={styles.actions}>
              <button
                className="btn"
                disabled={intent.isPending || !shareOpen}
                onClick={() =>
                  intent.mutate(undefined, {
                    onSuccess: (data) => {
                      setShareResult("");
                      void copy(data.link, "link");
                    },
                    onError: (e: Error) => setShareResult(e.message),
                  })
                }
              >
                {intent.isPending ? "生成中…" : "生成分享链接"}
              </button>
              {intent.data && (
                <button
                  className="btn alt"
                  disabled={claim.isPending || !intent.data.remainingToday}
                  onClick={() => claim.mutate(intent.data!.shareId)}
                >
                  {claim.isPending ? "领取中…" : "我已分享，领票"}
                </button>
              )}
            </div>
            {intent.data && (
              <p className={styles.link}>
                <code>{intent.data.link}</code>
                <button onClick={() => void copy(intent.data!.link, "link")}>
                  {copied === "link" ? "已复制" : "复制"}
                </button>
                <span>今日还可领 {intent.data.remainingToday} 次</span>
              </p>
            )}
            {shareResult && <p className={styles.error}>{shareResult}</p>}
            {report.data && (
              <p className={styles.link}>
                <span>邀请码 {report.data.inviteCode}</span>
                <button onClick={() => void copy(report.data!.inviteCode, "invite")}>
                  {copied === "invite" ? "已复制" : "复制邀请链接"}
                </button>
              </p>
            )}
          </section>

          <section className={`panel ${styles.holdings}`} aria-label="我的持仓">
            <div className={styles.heading}>
              <h2>我投过的作品</h2>
              <small>票数不公开，收盘后统一揭晓</small>
            </div>
            {!holdings.length ? (
              <p className={styles.hint}>
                还没投过作品，
                <Link to="/hall">去大厅挑一件</Link>。
              </p>
            ) : (
              <ul>
                {holdings.map((row) => {
                  const work = titles.get(row.workId);
                  return (
                    <li key={row.workId}>
                      <button onClick={() => open(row.workId)}>
                        <em>{work?.number ?? "—"}</em>
                        <b>{work?.title ?? row.workId}</b>
                      </button>
                      <span>{row.amount} 票</span>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
          <section className={`panel ${styles.works}`} aria-label="我的作品">
            <div className={styles.heading}>
              <h2>我的作品</h2>
              <small>最多 3 件，改稿后重新进审核</small>
            </div>
            {!mine.data?.length ? (
              <p className={styles.hint}>
                还没挂牌作品，<Link to="/hall">去挂牌大厅</Link>看看别人怎么写的。
              </p>
            ) : (
              <ul>
                {mine.data.map((work) => (
                  <MyWorkRow
                    key={work.workId}
                    work={work}
                    onSaved={() => void cache.invalidateQueries({ queryKey: ["myWorks"] })}
                  />
                ))}
              </ul>
            )}
          </section>

          <section className={`panel ${styles.ledger}`} aria-label="百元大钞流水">
            <div className={styles.heading}>
              <h2>百元大钞流水</h2>
              <small>
                {ledger.data?.items ? `共 ${ledger.data.items.length} 条` : "最近 60 条"}
              </small>
            </div>
            {!ledger.data ? (
              <Status query={ledger} />
            ) : (
              <>
                {ledger.data.expired && (
                  <p className={styles.hint}>
                    活动已收盘，未投出的 {ledger.data.expiredAmount} 元（
                    {ledger.data.expiredAmount / 100} 张）已作废。
                  </p>
                )}
                {!(ledger.data.items ?? []).length ? (
                  <p className={`${styles.hint} ${styles.empty}`}>还没有流水。</p>
                ) : (
                  <ul>
                    {(ledger.data.items ?? []).map((item) => (
                      <li key={item.ledgerId}>
                        <div>
                          {item.label}
                          {item.memo ? <small className={styles.hint}> · {item.memo}</small> : null}
                        </div>
                        <b className={item.delta >= 0 ? styles.plus : styles.minus}>
                          {item.delta >= 0 ? "+" : ""}
                          {item.delta}
                        </b>
                        <span>余 {item.balanceAfter}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </>
            )}
          </section>
        </>
      )}
    </div>
  );
}

const STATUS_TEXT: Record<string, string> = {
  pending: "待审核",
  listed: "已挂牌",
  paused: "已停牌",
  rejected: "已驳回",
};

/** 我的作品一行：状态、驳回原因，以及「改稿重提」。 */
function MyWorkRow({ work, onSaved }: { work: MyWork; onSaved: () => void }) {
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(work.title);
  const [description, setDescription] = useState("");
  const [note, setNote] = useState("");

  const save = useMutation({
    mutationFn: () =>
      api.editWork(work.workId, {
        title: title.trim() || undefined,
        description: description.trim() || undefined,
      }),
    onSuccess: () => {
      setNote("已重新提交审核，通过后自动上架");
      setEditing(false);
      onSaved();
    },
    onError: (e: Error) => setNote(e.message),
  });

  const tagClass =
    work.reviewStatus === "rejected"
      ? `${styles.tag} ${styles.rejected}`
      : work.reviewStatus === "halted"
        ? `${styles.tag} ${styles.paused}`
        : work.reviewStatus === "listed"
          ? `${styles.tag} ${styles.listed}`
          : styles.tag;

  return (
    <li>
      <div className={styles.row}>
        <div>
          <em>{work.number}</em>
          <b>{work.title}</b>
        </div>
        <span className={tagClass}>{STATUS_TEXT[work.status] ?? work.status}</span>
      </div>
      <small>
        {work.category} · {work.investors} 位投资人投过 · 提交于 {work.createdAt.slice(0, 10)}
      </small>
      {work.rejectReason && <small>驳回原因：{work.rejectReason}</small>}
      {work.haltedReason && <small>停牌说明：{work.haltedReason}</small>}
      {editing ? (
        <div className={styles.workForm}>
          <input
            value={title}
            aria-label="作品名"
            onChange={(event) => setTitle(event.target.value)}
          />
          <textarea
            value={description}
            aria-label="作品介绍"
            placeholder="补充改了什么（演示链接、截图、功能说明）"
            onChange={(event) => setDescription(event.target.value)}
          />
          <div className={styles.actions}>
            <button
              className="btn"
              disabled={save.isPending}
              onClick={() => save.mutate()}
            >
              {save.isPending ? "提交中…" : "提交重审"}
            </button>
            <button className="btn alt" onClick={() => setEditing(false)}>
              取消
            </button>
          </div>
        </div>
      ) : (
        <div className={styles.actions}>
          <button className="btn alt" onClick={() => setEditing(true)}>
            {work.reviewStatus === "rejected" ? "改稿重提" : "编辑作品"}
          </button>
        </div>
      )}
      {note && <small>{note}</small>}
    </li>
  );
}
