"""测试夹具：每个用例都用干净的存储、固定的时钟。"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import runtime_flags  # noqa: E402
from app.domain.clock import set_clock  # noqa: E402
from app.main import create_app  # noqa: E402
from app.security.ratelimit import limiter  # noqa: E402
from app.store import store  # noqa: E402

API = "/api/v1/events/vibe-2026"
VOTING = "2026-12-22T10:00:00+08:00"
LOCKED = "2026-12-29T10:00:00+08:00"


@pytest.fixture(autouse=True)
def clean_state():
    store.reset()
    limiter.reset()
    runtime_flags.reset()
    set_clock(VOTING)
    yield
    set_clock(None)
    store.reset()
    limiter.reset()
    runtime_flags.reset()


@pytest.fixture()
def client() -> TestClient:
    with TestClient(create_app()) as instance:
        yield instance


def auth(account_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer dev:{account_id}"}
