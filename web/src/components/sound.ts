import { useEffect, useState } from "react";

// 仪式音效引擎：Web Audio 实时合成，零音频素材。未开启时静默返回。
// AudioContext 遵循自动播放策略：只在用户手势之后才创建/恢复。
const KEY = "vibe-sound";
let enabled = true;
try {
  // 未选择过时默认开启；"0" 表示用户明确关闭过
  enabled = localStorage.getItem(KEY) !== "0";
} catch {
  // 隐私模式等场景下保持默认
}
const listeners = new Set<(on: boolean) => void>();

export function useSoundEnabled() {
  const [on, set] = useState(enabled);
  useEffect(() => {
    listeners.add(set);
    return () => {
      listeners.delete(set);
    };
  }, []);
  return on;
}

export function setSoundEnabled(on: boolean) {
  enabled = on;
  try {
    localStorage.setItem(KEY, on ? "1" : "0");
  } catch {
    // 忽略存储失败，仅影响跨会话记忆
  }
  for (const notify of listeners) notify(on);
}

let ctx: AudioContext | null = null;
let master: GainNode | null = null;

async function ready() {
  if (!("AudioContext" in window)) return null;
  if (!ctx) {
    ctx = new AudioContext();
    master = ctx.createGain();
    master.gain.value = 0.4;
    master.connect(ctx.destination);
  }
  if (ctx.state === "suspended") await ctx.resume().catch(() => {});
  return ctx.state === "running" ? ctx : null;
}

function tone(
  freq: number,
  start: number,
  duration: number,
  gain: number,
  type: OscillatorType = "sine",
) {
  const osc = ctx!.createOscillator();
  const env = ctx!.createGain();
  osc.type = type;
  osc.frequency.setValueAtTime(freq, start);
  env.gain.setValueAtTime(gain, start);
  env.gain.exponentialRampToValueAtTime(0.0001, start + duration);
  osc.connect(env).connect(master!);
  osc.start(start);
  osc.stop(start + duration + 0.05);
}

/** 开市钟：E3 钟体加五个非谐分音，长衰减。返回是否真的出声。 */
export async function playBell(): Promise<boolean> {
  if (!enabled) return false;
  if (!(await ready())) return false;
  const t = ctx!.currentTime + 0.02;
  tone(164.8, t, 3.2, 0.5);
  for (const [ratio, gain, dur] of [
    [2, 0.24, 2.2],
    [2.98, 0.16, 1.6],
    [3.76, 0.1, 1.1],
    [4.61, 0.06, 0.7],
  ] as const)
    tone(164.8 * ratio, t, dur, gain);
  return true;
}

/** 投币：短促上行叮声 */
export async function playCoin(): Promise<boolean> {
  if (!enabled) return false;
  if (!(await ready())) return false;
  const t = ctx!.currentTime + 0.02;
  tone(1318.5, t, 0.09, 0.3, "triangle");
  tone(1760, t + 0.07, 0.16, 0.24, "triangle");
  return true;
}

/** 成交和弦：上行琶音收尾 */
export async function playChime(): Promise<boolean> {
  if (!enabled) return false;
  if (!(await ready())) return false;
  const t = ctx!.currentTime + 0.02;
  [523.25, 659.25, 783.99].forEach((f, i) =>
    tone(f, t + i * 0.09, 0.5, 0.22, "triangle"),
  );
  tone(1046.5, t + 0.27, 0.9, 0.18, "triangle");
  return true;
}
