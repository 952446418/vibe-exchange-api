"""作品维度 token 榜：跨账号按 App URL 聚合，只算**已上架**赛道作品。

这里用直接落库的方式造 usage 快照与作品登记（与定时刷新/投稿写出来的结构一致），
这样每个用例能把 players / tokens / isTrack / status 摆成精确的值，不依赖观猹外网。
"""

from __future__ import annotations

from app.cache import cache
from app.domain.clock import iso, now
from app.models import TokendanceKeyRecord, TokendanceUsageRecord
from app.store import store
from tests.conftest import API, auth
from tests.test_tokendance_bind import _submit
from tests.test_tokendance_claim_batch import submit_with_url

TRACK_URL = "https://demo.example.com/app"
OTHER_URL = "https://other.example.com/x"
HALTED_URL = "https://halted.example.com/app"
ADMIN = auth("admin")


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


def _ranked(client) -> dict:
    """取榜单数据；先清缓存，避免上一条用例/写操作的 60 秒缓存把旧聚合带过来。"""
    cache.bump()
    resp = client.get(f"{API}/tokendance/works/ranking")
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def _listed(client, account: str) -> str:
    """登记并过审一件赛道作品，返回 workId。"""
    response = _submit(client, account)
    assert response.status_code == 200, response.text
    work_id = response.json()["data"]["workId"]
    approved = client.post(
        f"{API}/admin/works/{work_id}/review", headers=ADMIN, json={"approve": True}
    )
    assert approved.status_code == 200, approved.text
    return work_id


def test_work_ranking_aggregates_players_tokens_and_top(client) -> None:
    """三人同一赛事 URL：人数、总 token、calls 累加，top 按 tokens 降序取前三。"""
    _listed(client, "u-author")
    _seed("u-a", "甲", {TRACK_URL: _track_bucket(100, 2)})
    _seed("u-b", "乙", {TRACK_URL: _track_bucket(300, 3)})
    _seed("u-c", "丙", {TRACK_URL: _track_bucket(200, 1)})

    data = _ranked(client)
    assert data["window"] == "7d"
    assert len(data["items"]) == 1

    row = data["items"][0]
    assert row["appUrl"] == TRACK_URL
    assert row["players"] == 3
    assert row["totalTokens"] == 600
    assert row["totalCalls"] == 6
    assert row["workId"] is not None
    assert row["title"] == "能跑的小工具"
    assert [p["nickname"] for p in row["playerTokens"]] == ["乙", "丙", "甲"]
    assert [p["tokens"] for p in row["playerTokens"]] == [300, 200, 100]
    # 公开榜不露 accountId（schema 强类型，字段根本不会出现）
    assert all("accountId" not in p for p in row["playerTokens"])


def test_work_ranking_only_counts_listed_track_works(client) -> None:
    """榜按「当前 listed 且赛道」的 App URL 收口：不信任快照里的 isTrack。

    pending / rejected（驳回）作品不上榜；停牌（halted）后快照还在也不上榜。
    """
    _listed(client, "u-author")  # 对照组：上架的赛道作品在榜
    _seed("u-a", "甲", {TRACK_URL: _track_bucket(100)})

    # pending：新投稿默认状态
    pending = client.post(
        f"{API}/works",
        headers=auth("u-pending"),
        json={
            "title": "还在审核的小工具",
            "description": "一个还没过审的观猹赛道作品，描述写满三十个字以上避免校验不通过。",
            "category": "工具",
            "demoUrl": OTHER_URL,
            "tokenPay": True,
            "tokendanceTrack": True,
            "appUrl": OTHER_URL,
            "modelSlug": "glm-4.5-air",
        },
    )
    assert pending.status_code == 200, pending.text

    # rejected：过审后被驳回
    rejected = client.post(
        f"{API}/works",
        headers=auth("u-rejected"),
        json={
            "title": "被驳回的小工具",
            "description": "一个过审又被驳回的观猹赛道作品，描述写满三十个字以上避免校验不通过。",
            "category": "工具",
            "demoUrl": "https://third.example.com/app",
            "tokenPay": True,
            "tokendanceTrack": True,
            "appUrl": "https://third.example.com/app",
            "modelSlug": "glm-4.5-air",
        },
    )
    assert rejected.status_code == 200, rejected.text
    rejected_id = rejected.json()["data"]["workId"]
    assert (
        client.post(f"{API}/admin/works/{rejected_id}/review", headers=ADMIN, json={"approve": True}).status_code
        == 200
    )
    assert (
        client.post(
            f"{API}/admin/works/{rejected_id}/review",
            headers=ADMIN,
            json={"approve": False, "reason": "演示地址打不开"},
        ).status_code
        == 200
    )

    # halted：过审后停牌（App URL 与 u-author 的不同——一址一作）
    halted_submit = submit_with_url(client, "u-halted-author", HALTED_URL)
    assert halted_submit.status_code == 200, halted_submit.text
    halted_id = halted_submit.json()["data"]["workId"]
    assert (
        client.post(f"{API}/admin/works/{halted_id}/review", headers=ADMIN, json={"approve": True}).status_code
        == 200
    )
    assert (
        client.post(f"{API}/admin/works/{halted_id}/status", headers=ADMIN, json={"status": "halted"}).status_code
        == 200
    )

    # 三件不在榜的作品都有快照用量（isTrack=1，旧行为会把它们带上榜）
    _seed("u-b", "乙", {OTHER_URL: _track_bucket(900)})
    _seed("u-c", "丙", {"https://third.example.com/app": _track_bucket(800)})
    _seed("u-d", "丁", {HALTED_URL: _track_bucket(700)})

    data = _ranked(client)
    assert [item["appUrl"] for item in data["items"]] == [TRACK_URL]
    assert data["items"][0]["totalTokens"] == 100  # 只有对照组的甲


def test_work_ranking_excludes_non_track_urls(client) -> None:
    """非赛道作品（tokendanceTrack=False）的 URL 不计入，即使快照带 isTrack=1。"""
    _listed(client, "u-author")
    _seed("u-d", "丁", {TRACK_URL: _track_bucket(90)})

    data = _ranked(client)
    urls = [item["appUrl"] for item in data["items"]]
    assert urls == [TRACK_URL]
    assert data["items"][0]["totalTokens"] == 90


def test_work_ranking_excludes_invalid_keys_and_sorts_by_tokens(client) -> None:
    """无效 Key 的快照不算；两个赛事 URL 按 totalTokens 降序排。"""
    _listed(client, "u-author")
    url2 = "https://second.example.com/app"
    second = client.post(
        f"{API}/works",
        headers=auth("u-author-2"),
        json={
            "title": "第二件赛道作品",
            "description": "用来验证多 URL 排序的观猹赛道作品，描述写满三十个字以上避免校验不通过。",
            "category": "工具",
            "demoUrl": url2,
            "tokenPay": True,
            "tokendanceTrack": True,
            "appUrl": url2,
            "modelSlug": "glm-4.5-air",
        },
    )
    assert second.status_code == 200, second.text
    second_id = second.json()["data"]["workId"]
    assert (
        client.post(f"{API}/admin/works/{second_id}/review", headers=ADMIN, json={"approve": True}).status_code
        == 200
    )

    _seed("u-e", "戊", {TRACK_URL: _track_bucket(400), url2: _track_bucket(50)})
    _seed("u-f", "己", {TRACK_URL: _track_bucket(10)}, status="invalid")

    data = _ranked(client)
    assert [item["appUrl"] for item in data["items"]] == [TRACK_URL, url2]
    assert [item["totalTokens"] for item in data["items"]] == [400, 50]
    assert data["items"][0]["players"] == 1  # u-f 的 invalid Key 不计入


def test_work_ranking_truncates_player_tokens_to_top10(client) -> None:
    """>10 个玩家时 playerTokens 截断为 Top 10，按 tokens 降序、同分按 accountId 稳定。"""
    _listed(client, "u-author")
    for index in range(12):
        # 1..12 号：tokens 递减，截断后应留下 tokens 最高的前 10 个
        _seed(f"u-p{index:02d}", f"玩家{index}", {TRACK_URL: _track_bucket(100 - index)})

    data = _ranked(client)
    row = data["items"][0]
    assert row["players"] == 12  # 人数按去重账号算，不截断
    assert len(row["playerTokens"]) == 10
    assert [p["tokens"] for p in row["playerTokens"]] == [100, 99, 98, 97, 96, 95, 94, 93, 92, 91]
    assert [p["nickname"] for p in row["playerTokens"]] == [f"玩家{i}" for i in range(10)]
    assert all("accountId" not in p for p in row["playerTokens"])
