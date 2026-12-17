// Day 0 存储：进程内内存实现，接口形状与 db/schema.sql 对齐。
// 接真实数据库时只替换本文件的读写实现，路由和规则不动。

import { eventConfig } from "../config.ts";
import type { Account, FeedItem, Investment, Review, ShareClaim, Work } from "../types.ts";

const nowIso = () => new Date().toISOString();

const SEED: Array<[string, string, string, string, boolean]> = [
  ["猫猫驾驶舱", "阿木", "AI 游戏", "让猫咪当你的副驾，用声音驾驶飞船穿过星云。", false],
  ["浮岛书店", "林一", "AI 工具", "把读过的书，变成一座可以慢慢逛的云上书店。", false],
  ["唱片时光机", "小磁带", "其他", "把一段回忆压成一张会唱歌的私人唱片。", true],
  ["鲸落之前", "一颗蓝莓", "视频", "一头鲸鱼回到夜空的最后五分钟。", false],
  ["像素小助手", "椰子汽水", "办公", "在复古电脑里整理一天的灵感碎片。", false],
  ["开往云端", "北川", "视频", "用童年记忆生成一段穿过青山的火车旅程。", false],
  ["大鹅下班了", "栗子", "AI 游戏", "带办公室的大鹅准时打卡下班。", false],
  ["听见颜色", "小卷", "其他", "把照片的色彩翻译成音乐。", true],
  ["竹林电台", "半糖", "Personal Agent", "收听小熊猫的森林晚安故事。", false],
  ["调色板", "冬青", "AI 工具", "上传风景照，提取一套适合海报的主题色。", false],
  ["手帐", "小满", "办公", "将一天的碎片笔记整理成插画日记。", false],
  ["小队", "西柚", "AI 游戏", "指挥三只小机器人合作修好飞船。", false],
];

export const categories = [
  "AI 工具",
  "AI 游戏",
  "Agent 工作台",
  "视频",
  "办公",
  "Personal Agent",
  "情感陪伴",
  "其他",
];

class Store {
  accounts = new Map<string, Account>();
  works = new Map<string, Work>();
  /** key: `${accountId}|${workId}` -> amount */
  holdings = new Map<string, number>();
  investments: Investment[] = [];
  reviews: Review[] = [];
  feedItems: FeedItem[] = [];
  shareClaims: ShareClaim[] = [];
  idempotency = new Map<string, unknown>();

  constructor() {
    SEED.forEach(([title, author, category, description, tokenPay], index) => {
      const seq = String(index + 1).padStart(3, "0");
      this.works.set(`w-${seq}`, {
        workId: `w-${seq}`,
        number: `VIBE-${seq}`,
        title,
        description,
        category,
        coverUrl: null,
        demoUrl: "https://example.com/",
        videoUrl: null,
        tokenPay,
        author,
        authorId: `creator-${index + 1}`,
        avatarUrl: null,
        status: "listed",
        createdAt: nowIso(),
      });
    });
  }

  account(accountId: string, nickname?: string): Account {
    let a = this.accounts.get(accountId);
    if (!a) {
      a = {
        accountId,
        nickname: nickname || `投资人${accountId.slice(-4)}`,
        avatarUrl: null,
        balance: eventConfig.initialNotes * eventConfig.noteValue,
        reallocationsUsed: 0,
        createdAt: nowIso(),
      };
      this.accounts.set(accountId, a);
    }
    return a;
  }

  holdingKey(accountId: string, workId: string) {
    return `${accountId}|${workId}`;
  }

  holding(accountId: string, workId: string) {
    return this.holdings.get(this.holdingKey(accountId, workId)) ?? 0;
  }

  holdingsOf(accountId: string) {
    const out: Array<{ workId: string; amount: number }> = [];
    for (const [key, amount] of this.holdings) {
      const [owner, workId] = key.split("|");
      if (owner === accountId && amount > 0 && workId) out.push({ workId, amount });
    }
    return out;
  }

  votesFor(workId: string) {
    return this.investments
      .filter((i) => i.workId === workId && i.status === "valid")
      .reduce((sum, i) => sum + i.amount, 0);
  }

  addInvestment(input: {
    accountId: string;
    workId: string;
    amount: number;
    comment: string;
    idempotencyKey?: string | null;
  }): Investment {
    const inv: Investment = {
      investmentId: crypto.randomUUID(),
      accountId: input.accountId,
      workId: input.workId,
      amount: input.amount,
      comment: input.comment,
      status: "valid",
      createdAt: nowIso(),
      idempotencyKey: input.idempotencyKey ?? null,
    };
    this.investments.push(inv);
    const key = this.holdingKey(inv.accountId, inv.workId);
    this.holdings.set(key, (this.holdings.get(key) ?? 0) + inv.amount);
    const work = this.works.get(inv.workId);
    const account = this.accounts.get(inv.accountId);
    if (work && account) {
      this.feedItems.unshift({
        workId: work.workId,
        title: work.title,
        number: work.number,
        nickname: account.nickname,
        avatarUrl: account.avatarUrl,
        createdAt: inv.createdAt,
      });
      this.feedItems = this.feedItems.slice(0, 50);
    }
    return inv;
  }
}

export const store = new Store();
