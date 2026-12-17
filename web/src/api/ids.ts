/**
 * 生成 UUID v4。
 *
 * 不能直接用 `crypto.randomUUID()`：它只在安全上下文（https / localhost）存在，
 * 我们上线初期跑的是裸 IP 的 http 页面，那里 `crypto.randomUUID` 是 undefined，
 * 一投票就报 "crypto.randomUUID is not a function"。
 * 这里退回到 `getRandomValues`（非安全上下文也有），再退回到 Math.random。
 */
export function newId(): string {
  const c = globalThis.crypto as Crypto | undefined;
  if (c && typeof c.randomUUID === "function") return c.randomUUID();
  const bytes = new Uint8Array(16);
  if (c && typeof c.getRandomValues === "function") c.getRandomValues(bytes);
  else for (let i = 0; i < 16; i += 1) bytes[i] = Math.floor(Math.random() * 256);
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}
