"""收尾：双会话压一次灯态。

两路独立会话（各自 cookie）：
- 甲路：走五页（资源池/租约台/续约心跳/回收匣/租账互证）页面与接口，只读灯。
- 乙路：并发来回切同一池的启用/停用，写轨。
随后两路各自读灯与仓情，断言：库内启用=灯列、列表=详情、可申领随灯、仓情齐整。

用法（在 backend 目录）：
    python tests/压灯双会话.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["数据目录"] = tempfile.mkdtemp(prefix="lease-dual-")
os.environ["夹具目录"] = str(ROOT.parent / "fixtures")

from fastapi.testclient import TestClient  # noqa: E402

from app import seed  # noqa: E402
from app.factory import create_app  # noqa: E402

五页 = ["/资源池.html", "/租约台.html", "/续约心跳.html", "/回收匣.html", "/租账互证.html"]
池 = "pool-compute"


def _会话():
    c = TestClient(create_app())
    r = c.post("/api/登录", json={"账号": "admin", "密码": "123456"})
    assert r.status_code == 200
    return c


def _走五页(c: TestClient):
    for p in 五页:
        r = c.get(p)
        assert r.status_code == 200, f"{p} 打不开"
    for api in ["/api/资源池", "/api/租约", "/api/心跳", "/api/回收", "/api/互证", "/api/仓情"]:
        r = c.get(api)
        assert r.status_code == 200, f"{api} 打不开"


def _切(c: TestClient, 启用: bool):
    r = c.post("/api/资源池/启用", json={"池键": 池, "启用": 启用})
    assert r.status_code == 200, r.text
    return r.json()


def _读灯(c: TestClient):
    rows = {x["池键"]: x for x in c.get("/api/资源池").json()}
    return rows[池], c.get("/api/仓情").json()


def main() -> int:
    seed.初始化库()
    甲 = _会话()
    乙 = _会话()

    # 甲路先点齐五页
    _走五页(甲)
    _走五页(乙)

    # 乙路并发来回切启用，甲路同时压灯读
    def 写(i: int):
        return _切(乙, i % 2 == 0)

    def 读(_i: int):
        return _读灯(甲)

    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = []
        for i in range(30):
            futs.append(ex.submit(写, i))
            futs.append(ex.submit(读, i))
        for f in futs:
            f.result()

    # 收尾：停用后两路复打
    _切(乙, False)
    for 路, c in (("甲", 甲), ("乙", 乙)):
        行, 仓 = _读灯(c)
        详 = c.get("/api/资源池").json()
        详 = {x["池键"]: x for x in 详}[池]
        assert int(行["启用"]) == 0, f"{路}路：停用后列表灯仍亮"
        assert int(详["启用"]) == 0, f"{路}路：停用后详情灯仍亮"
        assert 行.get("可申领") is False, f"{路}路：可申领未随灯灭"
        assert 仓.get("poolamp_aligned") is True, f"{路}路：灯应齐整"

    # 库内行不得撕裂
    import sqlite3

    from app.db import 库路径

    conn = sqlite3.connect(库路径)
    try:
        撕裂 = conn.execute(
            "SELECT COUNT(*) FROM 资源池 WHERE COALESCE(启用,0) != COALESCE(灯列,0)"
        ).fetchone()[0]
    finally:
        conn.close()
    assert int(撕裂) == 0, "库内出现 启用/灯列 撕裂行"

    # 五页静态灯芯片都挂载
    for p in 五页:
        html = 甲.get(p).text
        assert 'id="poolamp-chip"' in html, f"{p} 缺启用灯芯片"

    print("双会话压灯：通过（五页×两路 + 并发写读 + 收尾停用复打）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
