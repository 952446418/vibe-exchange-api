// 统一时钟。测试与演练可用 VIBE_CLOCK 固定当前时间（ISO 字符串）。
let override: number | null = null;

export function setClock(iso: string | null): void {
  override = iso ? Date.parse(iso) : null;
}

if (process.env.VIBE_CLOCK) setClock(process.env.VIBE_CLOCK);

export function now(): Date {
  return override ? new Date(override) : new Date();
}
