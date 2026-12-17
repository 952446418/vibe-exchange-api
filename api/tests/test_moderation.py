"""内容安全：挡住导流、刷票黑话、粗俗辱骂。

误判成本不对称——被误挡的人会来问，挡不住的会挂在官网公开页上。
所以规则故意写窄，只认明确的几类文本。
"""

from __future__ import annotations

import pytest

from app.domain.moderation import scan

from .conftest import API, auth


@pytest.mark.parametrize(
    "text",
    [
        "这个作品不错，加微信 abc123 详聊",
        "想刷票的找我，量大从优",
        "我可以代投，稳进前十",
        "扫码进群一起玩",
        "傻逼作品别投了",
    ],
)
def test_blocked_texts(text: str) -> None:
    assert scan(text), text


@pytest.mark.parametrize(
    "text",
    [
        "演示很顺，美术风格统一，愿意押一票",
        "语音交互做得比同类好，猫咪视角很有代入感",
        "希望能加上多人协作模式",
    ],
)
def test_normal_comments_pass(text: str) -> None:
    assert scan(text) is None, text


def test_comment_with_contact_is_rejected(client) -> None:
    account = "u-mod-1"
    listed = client.get(
        f"{API}/works", params={"status": "listed", "limit": 1}
    ).json()["data"]["items"]
    work_id = listed[0]["workId"]

    response = client.post(
        f"{API}/works/{work_id}/reviews",
        headers=auth(account),
        json={"comment": "作品不错，加微信 abc123 详聊"},
    )
    assert response.status_code == 400, response.text
    assert response.json()["error"]["code"] == "CONTENT_BLOCKED"

    ok = client.post(
        f"{API}/works/{work_id}/reviews",
        headers=auth(account),
        json={"comment": "交互很顺，评语正常"},
    )
    assert ok.status_code in (200, 201), ok.text


def test_work_title_is_length_limited(client) -> None:
    response = client.post(
        f"{API}/works",
        headers=auth("u-mod-2"),
        json={
            "title": "长" * 41,
            "description": "正常介绍",
            "category": "AI 工具",
            "coverUrl": "",
            "demoUrl": "https://example.com/",
            "tokenPay": False,
        },
    )
    assert response.status_code == 400, response.text
    assert response.json()["error"]["code"] == "CONTENT_TOO_LONG"
