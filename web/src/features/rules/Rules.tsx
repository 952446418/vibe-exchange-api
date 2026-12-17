import { useLayoutEffect } from "react";
import { Link } from "react-router-dom";
import { Header } from "../../components/Header";
import { Crest } from "../../components/Icon";
import styles from "./Rules.module.css";

/**
 * 公开规则页：口径与后端一致，防刷标准也写出来。
 *
 * 为什么把判定标准公开：活动只有三天申诉窗口，规则藏着只会让被判罚的人来吵架；
 * 写清楚「什么算异常、判了怎么办」，运营的复核成本反而最低。
 */
const TIMELINE: [string, string, string][] = [
  ["12.15 – 12.20", "官宣与挂牌", "作品征集与接入引导，运营按日推「今日潜力股」"],
  ["12.21 – 12.27", "公开投票", "每日 12:00 午间大盘播报，投票与改投开放"],
  ["12.28 – 12.30", "封榜锁仓", "隐藏排名，禁止改投，仍可投新票"],
  ["12.31", "收盘结算", "剔除异常票后按有效票数定榜，公布 Vibe 王 Top 5 与最佳投资人"],
  ["2027.1.9", "北京颁奖", "Top 5 现场 Demo 与自由试玩"],
];

const VOTING: [string, string][] = [
  ["开局额度", "登录即领 3 张百元大钞，每张 100 票；虚拟计票，不可提现、不可交易"],
  ["分享加钞", "分享专属活动页，好友有效点击后每日最多再领 3 张，不设签到"],
  ["每投必评", "每次投票或改投都要写不少于 8 字的真实体验评语"],
  ["同一作品", "同一件作品只能投一次，想加注请投给其他作品"],
  ["分散原则", "余额花到 0 之前，必须已投过至少 2 件不同作品"],
  ["改投上限", "最多改投 3 次；12.28 起锁仓，禁止改投但仍可投新票"],
  ["自投限制", "创作者不能给自己的作品注资"],
  ["截止作废", "12.30 24:00 截止，未投出的百元大钞作废"],
];

const FAIR_PLAY: [string, string][] = [
  ["同设备多号", "同一台设备上的其他账号也投过同一件作品，该票标记待复核"],
  ["同 IP 聚集", "同一 IP 下有 3 个以上账号投同一件作品，该票标记待复核"],
  ["评语雷同", "评语与其他账号高度重复（去标点后比对），标记待复核"],
  ["新号突击", "注册 15 分钟内开始投票、或 10 分钟内连投 3 件以上，标记待复核"],
  ["自动熔断", "某件作品近 30 分钟内的票有六成以上命中上述信号，自动停牌「异动停牌复核中」"],
  ["人工复核", "运营逐条判定：有效保留、无效剔除并把本金退回投票人"],
  ["分享防刷", "分享凭证一次一用、当天累计上限，同一账号重复领不了"],
];

export function RulesPage() {
  useLayoutEffect(() => {
    document.title = "活动规则 · 2026 Vibe 年度小赏";
    window.scrollTo(0, 0);
  }, []);
  return (
    <div className="site">
      <Header />
      <main className="wrap interior">
        <section className={`panel ${styles.rules}`} aria-label="活动规则">
          <small className={styles.kicker}>VIBE　/　RULES</small>
          <h1>活动规则</h1>
          <p className={styles.lead}>
            一句话：拿百元大钞投你看好的 AI 作品，收盘按有效票数结算奖金；
            算力体验（TokenPay）是另一套系统，不折算成票。
          </p>

          <h2>时间线</h2>
          <ul className={styles.timeline}>
            {TIMELINE.map(([when, title, detail]) => (
              <li key={when}>
                <em>{when}</em>
                <b>{title}</b>
                <span>{detail}</span>
              </li>
            ))}
          </ul>

          <h2>投票规则</h2>
          <dl className={styles.list}>
            {VOTING.map(([key, value]) => (
              <div key={key}>
                <dt>{key}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>

          <h2>防刷与判罚标准</h2>
          <p className={styles.note}>
            异常只标记、不当场拦截——正常用户也可能命中（比如同事共用一台电脑）。
            命中的票进后台复核，结算时按有效票计算。
          </p>
          <dl className={styles.list}>
            {FAIR_PLAY.map(([key, value]) => (
              <div key={key}>
                <dt>{key}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>

          <h2>榜单与结算</h2>
          <ul className={styles.bullets}>
            <li>活动中不公开具体票数、金额与热度；12.28–12.30 隐藏排名，12.31 统一揭晓。</li>
            <li>创作者奖金池占总池 70%，Top 1–5 权重 25 / 15 / 12 / 10 / 8。</li>
            <li>投资人奖金池占总池 30%，按 Top 5 名次子池 40 / 30 / 15 / 10 / 5，再按个人对各作品的有效票占比分配。</li>
            <li>奖项：「2026 年度 Vibe 王」Top 5、「2026 最佳投资人」、「2026 Token 老吃家」。</li>
          </ul>

          <h2>隐私与数据</h2>
          <ul className={styles.bullets}>
            <li>账号可由 LinkGen 主站统一登录进入，也支持活动内账号；两套身份绑到同一个用户后持仓合并、额度不翻倍。</li>
            <li>反作弊只保存 IP 的哈希与设备指纹，不留明文 IP。</li>
            <li>后台所有敏感操作都留审计：谁、什么时候、做了什么，可导出核对。</li>
          </ul>

          <div className={styles.actions}>
            <Link className="btn" to="/hall">
              去挂牌大厅
            </Link>
            <Link className="btn alt" to="/me">
              我的投资
            </Link>
          </div>
        </section>
      </main>
      <footer>
        <Crest />
        <b>2026 Vibe 年度小赏</b>
        <small>虚拟算力币仅用于本次活动，不可提现或交易</small>
      </footer>
    </div>
  );
}
