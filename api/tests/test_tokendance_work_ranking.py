"""作品维度 token 榜：跨账号按 App URL 聚合，只算赛事桶。

这里用直接落库的方式造 usage 快照（与定时刷新写出来的结构一致），
这样每个用例能把 players / tokens / isTrack 摆成精确的值，不依赖观猹外网。
"""

from __future__ import annotations

from app.domain.clock import iso, now
from app.models import TokendanceKeyRecord, TokendanceUsageRecord
from app.store import store
from tests.conftest import API
from tests.test_tokendance_bind import _submit

TRACK_URL = "https://demo.example.com/app"
OTHER_URL = "https://other.example.com/x"


def _seed(
    account_id: str,
    nickname: str,
    app_urls: dict[str, dict[str, int]],
    *,
    status: str = "active",
) -> None:
    """造一个已绑定且带用量快照的账号；app_urls 就是快照里的 isTrack 桶。"""
    store.account(account_id, nickname)
    stamp = iso(now())
    store.put_tokendance_key(
        TokendanceKeyRecord(
            accountId=account_id,
            keyEnc="enc-for-test",
            status=status,  # type: ignore[arg-type]
            createdAt=stamp,
            updatedAt=stamp,
        )
    )
    store.put_tokendance_usage(
        TokendanceUsageRecord(
            accountId=account_id,
            windowKey="7d",
            appUrls=app_urls,
            refreshedAt=stamp,
        )
    )


def _track_bucket(tokens: int, calls: int = 1) -> dict[str, int]:
    return {"calls": calls, "cost": 0, "tokens": tokens, "isTrack": 1}


def _non_track_bucket(tokens: int) -> dict[str, int]:
    return {"calls": 1, "cost": 0, "tokens": tokens, "isTrack": 0}


def test_work_ranking_aggregates_players_tokens_and_top(client) -> None:
    """三人同一赛事 URL：人数、总 token、calls 累加，top 按 tokens 降序取前三。"""
    assert _submit(client, "u-author").status_code == 200  # 登记赛道作品，便于匹配作品信息
    _seed("u-a", "甲", {TRACK_URL: _track_bucket(100, 2)})
    _seed("u-b", "乙", {TRACK_URL: _track_bucket(300, 3)})
    _seed("u-c", "丙", {TRACK_URL: _track_bucket(200, 1)})

    resp = client.get(f"{API}/tokendance/works/ranking")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["window"] == "7d"
    assert len(data["items"]) == 1

    row = data["items"][0]
    assert row["appUrl"] == TRACK_URL
    assert row["players"] == 3
    assert row["totalTokens"] == 600
    assert row["totalCalls"] == 6
    assert row["workId"] is not None
    assert row["title"] == "能跑的小工具"
    assert [p["accountId"] for p in row["playerTokens"]] == ["u-b", "u-c", "u-a"]
    assert [p["tokens"] for p in row["playerTokens"]] == [300, 200, 100]
    assert [p["nickname"] for p in row["playerTokens"]] == ["乙", "丙", "甲"]


def test_work_ranking_excludes_non_track_urls(client) -> None:
    """isTrack=false 的桶（含非赛道作品的 URL）不计入。"""
    _seed("u-d", "丁", {TRACK_URL: _track_bucket(90), OTHER_URL: _non_track_bucket(999)})

    data = client.get(f"{API}/tokendance/works/ranking").json()["data"]
    urls = [item["appUrl"] for item in data["items"]]
    assert urls == [TRACK_URL]
    assert data["items"][0]["totalTokens"] == 90


def test_work_ranking_excludes_invalid_keys_and_sorts_by_tokens(client) -> None:
    """无效 Key 的快照不算；两个赛事 URL 按 totalTokens 降序排。"""
    url2 = "https://second.example.com/app"
    _seed("u-e", "戊", {TRACK_URL: _track_bucket(400), url2: _track_bucket(50)})
    _seed("u-f", "己", {TRACK_URL: _track_bucket(10)}, status="invalid")

    data = client.get(f"{API}/tokendance/works/ranking").json()["data"]
    assert [item["appUrl"] for item in data["items"]] == [TRACK_URL, url2]
    assert [item["totalTokens"] for item in data["items"]] == [400, 50]
    assert data["items"][0]["players"] == 1  # u-f 的 invalid Key 不计入
    # 没登记作品的 URL 仍能出现在榜上，作品字段留空
    assert data["items"][1]["workId"] is None
    assert data["items"][1]["title"] is None


def test_work_ranking_returns_all_players(client) -> None:
    """后端返回全量玩家明细，不截断；前端自己决定取前几名。"""
    _seed("u-p1", "一", {TRACK_URL: _track_bucket(10)})
    _seed("u-p2", "二", {TRACK_URL: _track_bucket(20)})
    _seed("u-p3", "三", {TRACK_URL: _track_bucket(30)})
    _seed("u-p4", "四", {TRACK_URL: _track_bucket(40)})

    data = client.get(f"{API}/tokendance/works/ranking").json()["data"]
    row = data["items"][0]
    assert row["players"] == 4
    # 全量 4 个都在，按 tokens 降序；后端不截断
    assert [p["accountId"] for p in row["playerTokens"]] == ["u-p4", "u-p3", "u-p2", "u-p1"]
    assert [p["tokens"] for p in row["playerTokens"]] == [40, 30, 20, 10]
