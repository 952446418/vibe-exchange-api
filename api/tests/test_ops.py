"""运营工具：每日榜单快照、结算名单导出、大盘缓存。

这三个是「活动跑起来之后才会疼」的地方：快照漏一天就补不回来，
导出格式财务打不开等于没做，缓存该失效不失效会把已经投票的人显示成没投。
"""

from __future__ import annotations

import csv
import io

from app.config import runtime_flags
from app.domain.clock import set_clock
from app.domain.snapshot import maybe_take_snapshot, take_snapshot
from app.store import store
from tests.conftest import API, auth

ADMIN = auth("admin")


def _invest(client, account: str, work: str, amount: int = 100, comment: str = "看好这个方向值得投一票"):
    return client.post(
        f"{API}/works/{work}/investments",
        headers=auth(account),
        json={"amount": amount, "comment": comment},
    )


# —— 每日 12:00 快照 ——


def test_snapshot_waits_until_noon() -> None:
    set_clock("2026-12-22T09:00:00+08:00")
    assert maybe_take_snapshot() is None
    assert store.list_rank_snapshots() == []

    set_clock("2026-12-22T12:00:30+08:00")
    payload = maybe_take_snapshot()
    assert payload is not None
    assert payload["day"] == "2026-12-22"
    assert payload["phase"] == "voting"


def test_snapshot_records_votes_and_is_idempotent(client) -> None:
    _invest(client, "u-snap-1", "w-001", 100)
    _invest(client, "u-snap-2", "w-001", 200)
    set_clock("2026-12-22T12:05:00+08:00")

    first = take_snapshot()
    votes = {row["workId"]: row["votes"] for row in first["works"]}
    assert votes["w-001"] == 300
    assert first["participants"] >= 2
    assert first["settlement"]["ranked"][0]["workId"] == "w-001"

    # 同一天再打一次：拿回同一份，不会被后到的数据覆盖
    _invest(client, "u-snap-3", "w-002", 100)
    second = take_snapshot()
    assert second == first


def test_snapshot_survives_lockdown_phase() -> None:
    set_clock("2026-12-29T13:00:00+08:00")  # 锁仓期，且已过 12:00
    payload = maybe_take_snapshot()
    assert payload is not None
    assert payload["phase"] == "locked"


def test_snapshot_skipped_before_open() -> None:
    set_clock("2026-12-18T13:00:00+08:00")
    assert maybe_take_snapshot() is None


def test_admin_can_take_and_list_snapshot(client) -> None:
    _invest(client, "u-snap-admin", "w-001", 100)
    set_clock("2026-12-23T12:00:10+08:00")

    taken = client.post(f"{API}/admin/snapshots", headers=ADMIN)
    assert taken.status_code == 200, taken.text
    data = taken.json()["data"]
    assert data["day"] == "2026-12-23"
    assert data["phase"] == "voting"
    assert data["works"] >= 1

    listed = client.get(f"{API}/admin/snapshots", headers=ADMIN)
    assert listed.status_code == 200
    body = listed.json()["data"]
    assert body["total"] == 1
    assert body["items"][0]["day"] == "2026-12-23"

    # 留痕：补打快照也要能在审计里查到
    audit = client.get(f"{API}/admin/audit", headers=ADMIN, params={"action": "snapshot.take"})
    rows = audit.json()["data"]["items"]
    assert [row["action"] for row in rows] == ["snapshot.take"]


def test_snapshot_refuses_before_open(client) -> None:
    """开盘前榜单是空的，补打出来只会是空壳，直接拒掉，免得库里躺着误导人的快照。"""
    set_clock("2026-12-18T13:00:00+08:00")
    response = client.post(f"{API}/admin/snapshots", headers=ADMIN)
    assert response.status_code == 409, response.text
    assert store.list_rank_snapshots() == []


def test_snapshot_requires_admin(client) -> None:
    assert client.post(f"{API}/admin/snapshots", headers=auth("u-snap-no")).status_code == 403


# —— 结算名单导出 ——


def _seed_two_ranked(client) -> None:
    _invest(client, "u-exp-a", "w-001", 200, "A 很看好这个方向值得支持")
    _invest(client, "u-exp-b", "w-001", 100, "B 也跟着投一点表示支持")
    _invest(client, "u-exp-c", "w-002", 200, "C 觉得第二件更有意思")


def test_export_settlement_ratio_only(client) -> None:
    _seed_two_ranked(client)
    response = client.get(f"{API}/admin/settlement/export", headers=ADMIN)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]

    text = response.content.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0][0] == "类型"
    creators = [row for row in rows[1:] if row[0] == "创作者"]
    investors = [row for row in rows[1:] if row[0] == "投资人"]
    assert [row[2] for row in creators] == ["VIBE-001", "VIBE-002"]
    assert creators[0][6] == "25%"
    assert creators[1][6] == "15%"
    # 奖金总额没定，金额列必须留空，不能瞎填
    assert all(row[7] == "" for row in creators + investors)
    # 投资人按占比降序，第一名吃到 30% 池子里的 40%×75%…总之不为 0
    assert float(investors[0][6].rstrip("%")) > 0
    summary = rows[-1]
    assert summary[0] == "合计"


def test_export_settlement_with_total_pool(client) -> None:
    _seed_two_ranked(client)
    response = client.get(
        f"{API}/admin/settlement/export", headers=ADMIN, params={"totalPool": 100000}
    )
    rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
    creators = [row for row in rows[1:] if row[0] == "创作者"]
    assert creators[0][7] == "25000.00"  # 25% × 10 万
    # 合计按「真发出去的份额」累加，不是抄总池
    totals = [row for row in rows if row[0] == "合计"][0]
    awarded = float(totals[6].rstrip("%"))
    assert totals[7] == f"{awarded / 100 * 100000:.2f}"


def test_export_settlement_without_any_award_is_zero(client) -> None:
    """一件作品都没上榜时，合计必须是 0.00，否则财务会按总额打钱。"""
    set_clock("2026-12-18T13:00:00+08:00")
    response = client.get(
        f"{API}/admin/settlement/export", headers=ADMIN, params={"totalPool": 100000}
    )
    rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
    totals = [row for row in rows if row[0] == "合计"]
    assert totals[0][7] == "0.00"
    # 一分钱都没发出去时，总池要能一眼看出「全部未分配」，而不是凭空消失
    unassigned = [row for row in rows if row[0] == "未分配"]
    assert unassigned[0][7] == "100000.00"


def test_export_settlement_requires_admin(client) -> None:
    response = client.get(f"{API}/admin/settlement/export", headers=auth("u-exp-no"))
    assert response.status_code == 403


# —— 大盘 / 榜单缓存 ——


def test_market_cache_hits_but_restamps_time(client) -> None:
    first = client.get(f"{API}/market").json()["data"]
    second = client.get(f"{API}/market").json()["data"]
    assert first["listed"] == second["listed"] == 12
    # 缓存的是统计值，asOf 必须每次都是新的
    assert second["asOf"] >= first["asOf"]


def test_write_invalidates_rankings_cache(client) -> None:
    before = client.get(f"{API}/rankings").json()["data"]
    assert before["items"] == []

    _invest(client, "u-cache-1", "w-001", 100)

    after = client.get(f"{API}/rankings").json()["data"]
    assert [row["workId"] for row in after["items"]] == ["w-001"]


def test_headline_change_shows_up_immediately(client) -> None:
    client.get(f"{API}/market")
    patched = client.patch(
        f"{API}/admin/event", headers=ADMIN, json={"headline": "锁仓倒计时 3 天"}
    )
    assert patched.status_code == 200
    assert runtime_flags.headline == "锁仓倒计时 3 天"
    assert client.get(f"{API}/market").json()["data"]["headline"] == "锁仓倒计时 3 天"
