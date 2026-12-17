/**
 * 主站 LinkGen 统一登录桥：拿主站签的活动票，换本活动的会话。
 *
 * 三个设计约束（都是踩过的现实）：
 * 1. **只在用户点按钮时才加载主站脚本**。活动页不该因为 linkgen.cc 挂了而首屏变慢或报错。
 * 2. **票必须由主站云函数签**。主站登录态在 CloudBase 会话文档里，前端 localStorage 里的
 *    user 对象可以随便改，所以「浏览器告诉我我是谁」不可信，只能认签名票据。
 * 3. **拿不到就安静失败**，回落到活动内一键进入（`VIBE_IDENTITY_MODE=both` 时两条路都在）。
 */

const ORIGIN = "https://linkgen.cc";
const ACTIVITY = "vibe2026";
const EVENT = "vibe-2026";

type LGCall = (action: string, payload?: Record<string, unknown>) => Promise<unknown>;

declare global {
  interface Window {
    __LGCALL?: LGCall;
  }
}

const scripts = new Map<string, Promise<void>>();

function loadScript(src: string): Promise<void> {
  const cached = scripts.get(src);
  if (cached) return cached;
  const task = new Promise<void>((resolve, reject) => {
    const el = document.createElement("script");
    el.src = src;
    el.async = true;
    el.onload = () => resolve();
    el.onerror = () => reject(new Error("主站脚本加载失败"));
    document.head.appendChild(el);
  });
  scripts.set(src, task);
  return task;
}

function waitForCall(timeoutMs = 8000): Promise<LGCall> {
  const started = Date.now();
  return new Promise((resolve, reject) => {
    const tick = () => {
      if (typeof window.__LGCALL === "function") return resolve(window.__LGCALL);
      if (Date.now() - started > timeoutMs) return reject(new Error("主站登录组件没有就绪"));
      setTimeout(tick, 200);
    };
    tick();
  });
}

/** 在任意返回结构里找票据：主站云函数不同版本包的层数不一样，别写死路径。 */
function findTicket(value: unknown, depth = 0): string {
  if (depth > 5 || value == null) return "";
  if (typeof value === "string") return value.startsWith("v1.") ? value : "";
  if (typeof value !== "object") return "";
  for (const item of Object.values(value as Record<string, unknown>)) {
    const hit = findTicket(item, depth + 1);
    if (hit) return hit;
  }
  return "";
}

/** 向主站要一张活动票。失败会把原因抛给调用方，由页面决定怎么提示。 */
export async function requestTicket(): Promise<string> {
  await Promise.all([
    loadScript(`${ORIGIN}/cloud.js?v=login2`),
    loadScript(`${ORIGIN}/auth.js?v=4`),
  ]);
  const call = await waitForCall();
  const result = await call("webAuth", { action: "activityTicket", activityId: ACTIVITY });
  const ticket = findTicket(result);
  if (!ticket) throw new Error("主站还没开通活动票，请稍后或用活动内账号进入");
  return ticket;
}

async function post<T>(path: string, ticket: string, token = ""): Promise<T> {
  const response = await fetch(`/api/v1/events/${EVENT}${path}`, {
    method: "POST",
    headers: {
      "content-type": "application/json",
      ...(token ? { authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ ticket }),
  });
  const body = await response.json();
  if (!response.ok || !body?.data)
    throw new Error(body?.error?.message ?? `主站登录失败（${response.status}）`);
  return body.data as T;
}

export type LinkgenSession = { token: string; userId: string; nickname: string; balance: number };

/** 用主站票据登录（首次进入自动开号）。 */
export async function loginWithTicket(ticket: string): Promise<LinkgenSession> {
  return post<LinkgenSession>("/auth/sso", ticket);
}

/** 已在本活动登录过：把主站身份绑到当前账号，旧号自动合并。 */
export async function bindWithTicket(ticket: string, token: string): Promise<LinkgenSession> {
  return post<LinkgenSession>("/auth/bind", ticket, token);
}
