"""测灯分裂甲：资源服务。

写停用后，列表灯 / 详情 / 设置（概览、可申领）必须立刻同步；停用池不得再放行申领。
两份展示源码（/static 与 backend/app/static）不得分裂。
"""

from pathlib import Path

import pytest

from app.services import 资源, 说明, 租约

# 夹具键：批量租约样例里出现的池
夹具池 = "pool-storage"


def test_写停用后列表灯立刻变(客):
    # 先确保处于启用
    r = 客.post("/api/资源池/启用", json={"池键": 夹具池, "启用": True})
    assert r.status_code == 200
    assert int(r.json()["启用"]) == 1

    # 写停用
    r = 客.post("/api/资源池/启用", json={"池键": 夹具池, "启用": False})
    assert r.status_code == 200

    # 详情灯必须灭
    详情 = r.json()
    assert int(详情["启用"]) == 0, "详情仍亮启用"

    # 列表灯必须同步灭（甲口：已停用灯仍亮启用则此处先红）
    列表 = {x["池键"]: x for x in 客.get("/api/资源池").json()}
    行 = 列表[夹具池]
    assert int(行["启用"]) == 0, "停用后列表灯仍亮启用"

    # 设置：可申领必须随灯同步
    assert 行.get("可申领") == bool(int(行["启用"])), "可申领未随灯同步"
    assert 行["可申领"] is False

    # 设置：概览的启用池数与列表灯同源
    概览 = 客.get("/api/概览").json()
    assert 概览["启用池"] == sum(1 for x in 列表.values() if int(x["启用"] == 1))


def test_停用后申领必须拒(净库):
    资源.改启用(夹具池, False)
    with pytest.raises(ValueError):
        租约.申领({"池键": 夹具池, "租户": "team-demo", "立即生效": True})


def test_两份展示源码同步():
    根 = Path(__file__).resolve().parents[2] / "static"
    服 = Path(__file__).resolve().parents[1] / "app" / "static"
    for p in sorted(根.rglob("*")):
        if not p.is_file():
            continue
        q = 服 / p.relative_to(根)
        assert q.is_file(), f"展示源缺失: {q}"
        a = p.read_bytes().replace(b"\r\n", b"\n")
        b = q.read_bytes().replace(b"\r\n", b"\n")
        assert a == b, f"两份展示源码不一致: {p}"
