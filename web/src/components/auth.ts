import { useEffect, useState } from "react";

// 活动身份会话：令牌、用户 ID 与昵称存本地，供请求头与头部展示使用。
const TOKEN = "vibe-token";
const NICK = "vibe-nickname";
const UID = "vibe-userid";
let state = { token: "", nickname: "", userId: "" };
try {
  state = {
    token: localStorage.getItem(TOKEN) ?? "",
    nickname: localStorage.getItem(NICK) ?? "",
    userId: localStorage.getItem(UID) ?? "",
  };
} catch {
  // 隐私模式下会话不跨会话保留
}
const listeners = new Set<
  (s: { token: string; nickname: string; userId: string }) => void
>();

function emit() {
  for (const notify of listeners) notify({ ...state });
}

export function useAuth() {
  const [s, set] = useState(state);
  useEffect(() => {
    listeners.add(set);
    return () => {
      listeners.delete(set);
    };
  }, []);
  return { signedIn: !!s.token, nickname: s.nickname, userId: s.userId };
}

export function signIn(token: string, nickname: string, userId: string) {
  state = { token, nickname, userId };
  try {
    localStorage.setItem(TOKEN, token);
    localStorage.setItem(NICK, nickname);
    localStorage.setItem(UID, userId);
  } catch {
    // 忽略存储失败，仅影响跨会话保留
  }
  emit();
}

export function signOut() {
  state = { token: "", nickname: "", userId: "" };
  try {
    localStorage.removeItem(TOKEN);
    localStorage.removeItem(NICK);
    localStorage.removeItem(UID);
  } catch {
    // 忽略存储失败
  }
  emit();
}
