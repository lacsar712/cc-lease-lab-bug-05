import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture()
def 净库(monkeypatch):
    """每条用例一个全新 SQLite 库，避免跨用例账实污染。"""
    from app import db, seed

    目录 = Path(tempfile.mkdtemp(prefix="lease-lamp-"))
    monkeypatch.setattr(db, "数据目录", 目录)
    monkeypatch.setattr(db, "库路径", 目录 / "租约台.db")
    seed.初始化库()
    return 目录


@pytest.fixture()
def 客(净库):
    """已登录的会话客户端。"""
    from fastapi.testclient import TestClient

    from app.factory import create_app

    client = TestClient(create_app())
    r = client.post("/api/登录", json={"账号": "admin", "密码": "123456"})
    assert r.status_code == 200
    return client
