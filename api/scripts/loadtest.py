"""只读/写入压测：看三天活动里到底能扛多少人同时刷。

为什么要单独一个脚本：`pytest` 验的是规则对不对，不是并发下的延迟和吞吐。
开盘那几分钟所有人一起刷大盘，需要一条可复现的基线，出问题时有得对比。

用法：
    # 读压测（默认）：打大盘/榜单/作品列表，只读不改数据，可以直接对线上跑
    python scripts/loadtest.py --base http://127.0.0.1:4321 --concurrency 50 --seconds 20

    # 写压测：领票 + 投票，会真的落库，只允许打本机/测试库
    python scripts/loadtest.py --base http://127.0.0.1:4321 --scenario write --concurrency 20 --seconds 10

线上读压测走 `/vibe` 前缀：
    python scripts/loadtest.py --base http://115.190.122.24/vibe --concurrency 50 --seconds 20
"""

from __future__ import annotations

import argparse
import asyncio
import random
import statistics
import sys
import time
from collections import Counter

import httpx

EVENT = "/api/v1/events/vibe-2026"
READ_PATHS = [
    f"{EVENT}/market",
    f"{EVENT}/feed",
    f"{EVENT}/rankings?board=main",
    f"{EVENT}/works?limit=12",
    f"{EVENT}/awards",
]
LOCAL_HOSTS = {"127.0.0.1", "localhost", "172.17.0.1"}


def percentile(values: list[float], ratio: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(ratio * (len(ordered) - 1)))))
    return ordered[index]


async def read_worker(client: httpx.AsyncClient, base: str, until: float, stats: dict) -> None:
    while time.perf_counter() < until:
        path = random.choice(READ_PATHS)
        started = time.perf_counter()
        try:
            response = await client.get(base + path)
            stats["codes"][response.status_code] += 1
            if response.status_code >= 400:
                stats["errors"].append(f"{response.status_code} {path}")
        except Exception as exc:  # noqa: BLE001 - 压测就是要计数所有失败
            stats["errors"].append(f"{type(exc).__name__} {path}")
        stats["latency"].append((time.perf_counter() - started) * 1000)


async def write_worker(
    client: httpx.AsyncClient, base: str, until: float, stats: dict, index: int
) -> None:
    """每个虚拟用户自己开号、领票、投第一件在架作品，模拟开盘的写路径。"""
    uid = f"load-{int(time.time())}-{index}"
    token = ""
    works: list[str] = []
    while time.perf_counter() < until:
        started = time.perf_counter()
        try:
            if not token:
                response = await client.post(
                    base + f"{EVENT}/auth/session", json={"nickname": f"压测{index}"}
                )
                body = response.json()
                token = (body.get("data") or {}).get("token", "")
                stats["codes"][response.status_code] += 1
            elif not works:
                response = await client.get(base + f"{EVENT}/works?limit=12")
                works = [row["workId"] for row in (response.json().get("data") or {}).get("items", [])]
                stats["codes"][response.status_code] += 1
            else:
                work_id = random.choice(works)
                response = await client.post(
                    base + f"{EVENT}/works/{work_id}/investments",
                    json={"amount": 100, "comment": f"压测投票 {uid}"},
                    headers={"authorization": f"Bearer {token}", "Idempotency-Key": f"{uid}-{work_id}"},
                )
                stats["codes"][response.status_code] += 1
                if response.status_code >= 400:
                    stats["errors"].append(f"{response.status_code} invest {work_id}")
        except Exception as exc:  # noqa: BLE001
            stats["errors"].append(f"{type(exc).__name__} write {index}")
        stats["latency"].append((time.perf_counter() - started) * 1000)


async def run(base: str, concurrency: int, seconds: int, scenario: str) -> int:
    limits = httpx.Limits(max_connections=concurrency * 2, max_keepalive_connections=concurrency)
    timeout = httpx.Timeout(10.0)
    stats: dict = {"latency": [], "codes": Counter(), "errors": []}
    until = time.perf_counter() + seconds

    async with httpx.AsyncClient(limits=limits, timeout=timeout) as client:
        if scenario == "read":
            tasks = [read_worker(client, base, until, stats) for _ in range(concurrency)]
        else:
            tasks = [write_worker(client, base, until, stats, i) for i in range(concurrency)]
        started = time.perf_counter()
        await asyncio.gather(*tasks)
        elapsed = time.perf_counter() - started

    latency = stats["latency"]
    total = len(latency)
    ok = sum(count for code, count in stats["codes"].items() if code < 400)
    print(f"场景     {scenario}")
    print(f"目标     {base}")
    print(f"并发     {concurrency}　时长 {elapsed:.1f}s")
    print(f"请求数   {total}　成功 {ok}　RPS {total / elapsed:.1f}")
    print(f"延迟ms   p50 {percentile(latency, 0.5):.0f}　p95 {percentile(latency, 0.95):.0f}"
          f"　p99 {percentile(latency, 0.99):.0f}　max {max(latency or [0]):.0f}"
          f"　均值 {statistics.fmean(latency) if latency else 0:.0f}")
    print("状态码   " + ", ".join(f"{code}×{count}" for code, count in sorted(stats["codes"].items())))
    if stats["errors"]:
        sample = Counter(stats["errors"]).most_common(5)
        print("失败样本 " + "; ".join(f"{msg}×{count}" for msg, count in sample))
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="活动接口压测（读多写少）")
    parser.add_argument("--base", default="http://127.0.0.1:4321", help="服务根地址，线上是 http://<ip>/vibe")
    parser.add_argument("--concurrency", type=int, default=50)
    parser.add_argument("--seconds", type=int, default=20)
    parser.add_argument("--scenario", choices=["read", "write"], default="read")
    args = parser.parse_args()

    base = args.base.rstrip("/")
    if args.scenario == "write":
        host = base.split("//", 1)[-1].split("/", 1)[0].split(":")[0]
        if host not in LOCAL_HOSTS:
            print(f"写压测会真的落库，只允许打本机/测试地址（当前 {host}）", file=sys.stderr)
            return 2
    return asyncio.run(run(base, args.concurrency, args.seconds, args.scenario))


if __name__ == "__main__":
    raise SystemExit(main())
