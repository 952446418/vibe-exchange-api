import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { loginAccount, registerAccount, applySession } from "../api/account";
import styles from "./AccountForm.module.css";

type Mode = "login" | "register";

/** 邮箱密码登录/注册。活动内唯一账号入口，不依赖主站。 */
export function AccountForm({
  title = "登录活动",
  hint,
  onDone,
}: {
  title?: string;
  hint?: string;
  onDone?: () => void;
}) {
  const cache = useQueryClient();
  const [mode, setMode] = useState<Mode>("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [nickname, setNickname] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const session =
        mode === "login"
          ? await loginAccount(email.trim(), password)
          : await registerAccount({
              email: email.trim(),
              password,
              nickname: nickname.trim(),
            });
      applySession(session);
      for (const key of [["wallet"], ["investorReport"], ["myWorks"], ["walletLedger"]])
        void cache.invalidateQueries({ queryKey: key });
      onDone?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : "操作失败，请稍后重试");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className={styles.form} onSubmit={submit}>
      <div className={styles.tabs} role="tablist" aria-label="登录方式">
        <button
          type="button"
          role="tab"
          aria-selected={mode === "login"}
          className={mode === "login" ? styles.tabOn : styles.tab}
          onClick={() => {
            setMode("login");
            setError("");
          }}
        >
          登录
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={mode === "register"}
          className={mode === "register" ? styles.tabOn : styles.tab}
          onClick={() => {
            setMode("register");
            setError("");
          }}
        >
          注册
        </button>
      </div>
      <label className={styles.field}>
        <span>邮箱</span>
        <input
          type="email"
          autoComplete="email"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="you@example.com"
        />
      </label>
      <label className={styles.field}>
        <span>密码</span>
        <input
          type="password"
          autoComplete={mode === "login" ? "current-password" : "new-password"}
          required
          minLength={8}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="至少 8 位，含字母和数字"
        />
      </label>
      {mode === "register" && (
        <label className={styles.field}>
          <span>昵称（选填）</span>
          <input
            type="text"
            maxLength={16}
            value={nickname}
            onChange={(e) => setNickname(e.target.value)}
            placeholder="不填就用邮箱前缀"
          />
        </label>
      )}
      <button className="btn" type="submit" disabled={busy}>
        {busy ? "处理中…" : mode === "login" ? title : "注册并领 3 张百元大钞"}
      </button>
      {hint && <p className={styles.hint}>{hint}</p>}
      {error && (
        <p className={styles.error} role="alert">
          {error}
        </p>
      )}
    </form>
  );
}
