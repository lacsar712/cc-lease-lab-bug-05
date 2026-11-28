"""测灯分裂乙：灯态服务（互证 / 仓情）。

互证（账实互证）必须按库内真值判池是否可申领；不得按页上亮灯误判。
仓情不得硬编码 aligned=true 假绿。
"""

from app.services import 互证, 资源, 说明


def test_互证按库内真值而非亮灯(净库):
    池 = "pool-storage"
    资源.改启用(池, False)

    # 库内真值：停用
    真 = 资源.一条(池)
    assert int(真["启用"]) == 0

    报告 = 互证.跑一次()
    池表 = {x["池键"]: x for x in 说明.资源池列表()}

    # 乙口：若互证按亮灯误判池仍可申，则亮灯标记与真值不一致 → 此处先红
    for 键, 行 in 池表.items():
        if int(行["启用"]) == 0:
            assert 行.get("可申领") is False, f"{键} 已停用但互证视图判可申领"

    # 互证结论里的池占用计数须与库内启用池口径可复核
    assert "是否全部对齐" in 报告


def test_仓情不得假绿(客, 净库):
    from app.db import 连接
    from app.services import 资源

    池 = "pool-storage"
    资源.改启用(池, True)

    # 仓情对齐必须是派生值：无分裂时应为 True
    assert 客.get("/api/仓情").json().get("poolamp_aligned") is True

    # 注入旧灯轨漂移（模拟旧灯快照回刷 / 双轨未同步）：只改灯列，不动真值启用
    conn = 连接()
    try:
        conn.execute("UPDATE 资源池 SET 灯列=0 WHERE 池键=?", (池,))
        conn.commit()
    finally:
        conn.close()

    # 库内真值仍启用
    assert int(资源.一条(池)["启用"]) == 1
    # 乙口：存在启用/灯列分裂仍报 aligned=true 即为假绿
    assert 客.get("/api/仓情").json().get("poolamp_aligned") is False, (
        "启用与灯列分裂，仓情仍报 aligned=true（假绿）"
    )
