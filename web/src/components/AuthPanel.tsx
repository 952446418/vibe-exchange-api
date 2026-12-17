import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, authSession } from "../api/client";
import { useQuery } from "@tanstack/react-query";
import { Amount } from "./Amount";
import { Dialog } from "./Dialog";
import { signIn, signOut, useAuth } from "./auth";
import { useNavigation } from "./navigation";

export function AuthPanel() {
  const { open } = useNavigation();
  const { signedIn, nickname, userId } = useAuth();
  const cache = useQueryClient();
  const demoMode = import.meta.env.VITE_BROWSER_DEMO === "true";
  const wallet = useQuery({
    queryKey: ["wallet"],
    queryFn: api.wallet,
    enabled: signedIn,
    retry: false,
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  if (signedIn)
    return (
      <Dialog title="活动钱包">
        <p>
          当前身份：<b>{nickname}</b>
        </p>
        <p>
          用户 ID：<b>{userId}</b>
        </p>
        <p>
          当前余额：<b><Amount value={wallet.data?.balance ?? 0} /></b>　·　已投 {wallet.data?.investedWorks ?? 0} 件作品
        </p>
        <p>改投次数：{wallet.data?.reallocationsUsed ?? 0} / {wallet.data?.reallocationLimit ?? 3}</p>
        <p>演示身份进入活动时获得 3 张百元大钞；百元票只计票、不折现。</p>
        <p>浏览器演示不发放分享奖励、不连接主站账号。所有互动仅在当前页面内存中生效，刷新后重置。</p>
        <div className="actions">
          <button
            className="btn alt"
            onClick={() => {
              signOut();
              void cache.invalidateQueries({ queryKey: ["investorReport"] });
            }}
          >
            退出登录
          </button>
          <button className="btn" onClick={() => open("")}>
            继续逛
          </button>
        </div>
      </Dialog>
    );

  async function enter() {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      if (!import.meta.env.DEV && !demoMode)
        throw new Error("主站登录接口尚未配置；当前活动登录仅支持本地模拟。");
      const session = await authSession();
      signIn(session.token, session.nickname, session.userId);
      void cache.invalidateQueries({ queryKey: ["investorReport"] });
      void cache.invalidateQueries({ queryKey: ["wallet"] });
      open("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "未能进入活动");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog title={import.meta.env.DEV || demoMode ? "浏览器演示身份" : "主站登录接入中"}>
      <p>
        {demoMode || import.meta.env.DEV
          ? "这是浏览器演示身份。所有互动只保留在当前页面内存中，刷新后重置。"
          : "活动页不创建账号。主站登录接口接通后，可使用主站账号参加活动。"}
      </p>
      <p>演示身份获得 3 张百元大钞；不会真实发放分享奖励或保存参与数据。</p>
      {error && <p role="alert">{error}</p>}
      <div className="actions">
        <button className="btn alt" onClick={() => open("")}>
          先逛逛大厅
        </button>
        <button disabled={busy} className="btn" onClick={() => void enter()}>
          {busy ? "处理中…" : demoMode || import.meta.env.DEV ? "进入演示" : "等待主站登录接入"}
        </button>
      </div>
    </Dialog>
  );
}
