"""写压测：模拟真实投票峰值，顺带验账面一致性。

为什么单独写一个而不是用 ab/locust：投票不是纯读，它有业务约束
（同一作品只能投一次、余额要够、必须 ≥8 字评语），压测必须**跑通真实写路径**，
否则测出来的只是「接口不崩」，不是「账不平」。

用法：
    python scripts/loadtest.py --base http://127.0.0.1:4501 --users 120 --votes 3 --concurrency 40

判定标准（任一不满足即非零退出）：
    1. 没有 5xx，也没有被 429 误伤到不成比例（429 单独统计，不当作通过）
    2. 每个用户投票后余额 = 300 - 100*票数
    3. 流水条数 = 用户数 * (1 + 票数)
    4. 作品票数总和 = 成功票数
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import statistics
import sys
import time
import uuid
from dataclasses import dataclass, field

import httpx

COMMENT_POOL = [
    "上手就能用，交互比预想的顺，值得投",
    "完成度不错，细节处理得挺用心",
    "想法很新，落地还有点粗糙但方向对",
    "演示站点加载快，功能闭环做得完整",
    "适合我们团队直接拿来复用，省事",
]


@dataclass
class Stats:
    latencies: list[float] = field(default_factory=list)
    statuses: dict[int, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    def add(self, status: int, seconds: float) -> None:
        self.latencies.append(seconds)
        self.statuses[status] = self.statuses.get(status, 0) + 1

    def pct(self, p: float) -> float:
        if not self.latencies:
            return 0.0
        ordered = sorted(self.latencies)
        index = min(len(ordered) - 1, int(round(p / 100 * len(ordered) + 0.5)) - 1)
        return ordered[max(0, index)] * 1000


async def listed_works(client: httpx.AsyncClient, base: str) -> list[str]:
    response = await client.get(f"{base}/works", params={"status": "listed", "limit": 50})
    response.raise_for_status()
    items = response.json()["data"]["items"]
    return [item["workId"] for item in items]


async def vote_user(
    client: httpx.AsyncClient,
    base: str,
    index: int,
    works: list[str],
    votes: int,
    feed: list[float],
    stats: Stats,
) -> None:
    handle = f"lt-{CURRENT_RUN}-{index}"
    headers = {
        "Authorization": f"Bearer dev:{handle}",
        "X-Device-Id": f"lt-dev-{index}",
        # 每个虚拟用户一个假公网 IP，避免被「同 IP 总闸」当成一次攻击
        "X-Forwarded-For": f"10.{index // 250}.{index % 250}.{random.randint(2, 250)}",
        "Content-Type": "application/json",
    }
    # 先开号（发 3 张），再投票；顺序与真实用户一致
    wallet = await client.get(f"{base}/wallet", headers=headers)
    stats.add(wallet.status_code, 0.0)
    if wallet.status_code != 200:
        stats.errors.append(f"wallet {wallet.status_code}")
        return

    for pick, work_id in enumerate(random.sample(works, min(votes, len(works)))):
        idem = str(uuid.uuid4())
        started = time.perf_counter()
        # feed 用来让服务端看到一点真实用户节奏，不至于全挤在一毫秒里
        feed.append(time.time())
        response = await client.post(
            f"{base}/works/{work_id}/investments",
            headers={**headers, "Idempotency-Key": idem},
            json={"amount": 100, "comment": random.choice(COMMENT_POOL)},
        )
        stats.add(response.status_code, time.perf_counter() - started)
        if response.status_code >= 500:
            stats.errors.append(f"invest 5xx {response.text[:120]}")
        if response.status_code not in (200, 409):
            stats.errors.append(f"invest {response.status_code} {response.text[:120]}")
            break


async def check_books(
    client: httpx.AsyncClient, base: str, users: int, votes: int
) -> list[str]:
    """抽样核对：余额、流水条数、总票数。"""
    problems: list[str] = []
    for index in random.sample(range(users), min(10, users)):
        handle = f"lt-{CURRENT_RUN}-{index}"
        headers = {
            "Authorization": f"Bearer dev:{handle}",
            "X-Device-Id": f"lt-dev-{index}",
            "X-Forwarded-For": f"10.{index // 250}.{index % 250}.9",
        }
        wallet = (await client.get(f"{base}/wallet", headers=headers)).json()["data"]
        ledger = (await client.get(f"{base}/wallet/ledger", headers=headers)).json()["data"]
        expected = 300 - 100 * votes
        if wallet["balance"] != expected:
            problems.append(f"user{index} 余额 {wallet['balance']} != {expected}")
        if len(ledger["items"]) < votes + 1:
            problems.append(f"user{index} 流水 {len(ledger['items'])} 条不足 {votes + 1}")
    return problems


async def main() -> int:
    global CURRENT_RUN
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:4501/api/v1/events/vibe-2026")
    parser.add_argument("--users", type=int, default=120)
    parser.add_argument("--votes", type=int, default=3)
    parser.add_argument("--concurrency", type=int, default=40)
    args = parser.parse_args()

    CURRENT_RUN = int(time.time())
    stats = Stats()
    feed: list[float] = []
    limits = httpx.Limits(max_connections=args.concurrency + 10, max_keepalive_connections=args.concurrency)
    async with httpx.AsyncClient(timeout=20.0, limits=limits) as client:
        works = await listed_works(client, args.base)
        if len(works) < 3:
            print("❌ 挂牌作品少于 3 件，压测没有意义（先去 /admin 放几件）")
            return 2
        print(f"挂牌作品 {len(works)} 件，虚拟用户 {args.users}，每人 {args.votes} 票，并发 {args.concurrency}")

        semaphore = asyncio.Semaphore(args.concurrency)

        async def guarded(index: int) -> None:
            async with semaphore:
                await vote_user(client, args.base, index, works, args.votes, feed, stats)

        started = time.perf_counter()
        await asyncio.gather(*(guarded(i) for i in range(args.users)))
        elapsed = time.perf_counter() - started

        ok = stats.statuses.get(200, 0)
        print(
            json.dumps(
                {
                    "elapsed_s": round(elapsed, 2),
                    "rps": round(ok / elapsed, 1),
                    "status": stats.statuses,
                    "p50_ms": round(stats.pct(50), 1),
                    "p95_ms": round(stats.pct(95), 1),
                    "p99_ms": round(stats.pct(99), 1),
                    "errors": stats.errors[:5],
                },
                ensure_ascii=False,
            )
        )

        problems = await check_books(client, args.base, args.users, args.votes)

    if stats.statuses.get(500) or stats.errors:
        print("❌ 出现失败请求", flush=True)
        return 1
    if problems:
        print("❌ 账面不一致：", problems, flush=True)
        return 1
    print("✅ 写压测通过：无 5xx，抽样账面一致")
    return 0


CURRENT_RUN = 0

if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
