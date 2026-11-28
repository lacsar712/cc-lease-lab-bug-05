"""测灯分裂丙：争用。

改启用（写轨）与读灯 / 申领（读轨）并发互打，不得互盖。
并发结束后：库内启用与灯列一致、列表与详情同读、停用池一律拒申领。
"""

from concurrent.futures import ThreadPoolExecutor

from app.services import 资源, 说明, 租约

池 = "pool-compute"


def _一写再读(i: int):
    启用 = i % 2 == 0
    try:
        资源.改启用(池, 启用)
    except Exception as e:  # 锁竞争重试用例外不算缺陷
        return ("w", str(e))
    return ("w", 启用)


def _一读(i: int):
    """各取一次快照；每次快照内必须自洽（可申领随灯），跨快照的先后差异属正常并发。"""
    try:
        行 = {x["池键"]: x for x in 说明.资源池列表()}[池]
        详 = 资源.一条(池)
        return ("r", 行, 详)
    except Exception as e:
        return ("r", str(e))


def test_写读并发不互盖(净库):
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = []
        for i in range(40):
            futs.append(ex.submit(_一写再读, i))
            futs.append(ex.submit(_一读, i))
        out = [f.result() for f in futs]

    # 每个单次快照内：可申领必须随灯同读，不得分裂。
    for item in out:
        if item[0] == "r" and len(item) == 3:
            _, 行, 详 = item
            assert 行.get("可申领") == bool(int(行["启用"])), "列表快照内可申领与灯不同读"
            assert 详.get("可申领") == bool(int(详["启用"])), "详情快照内可申领与灯不同读"

    # 库内行不得撕裂：启用与归档灯列始终同值（无半个状态）。
    from app.db import 连接

    conn = 连接()
    try:
        撕裂 = conn.execute(
            "SELECT COUNT(*) FROM 资源池 WHERE COALESCE(启用,0) != COALESCE(灯列,0)"
        ).fetchone()[0]
    finally:
        conn.close()
    assert int(撕裂) == 0, "并发后库内出现 启用/灯列 撕裂行"

    # 收尾：强制停用，随后必须拒申领
    资源.改启用(池, False)
    行 = {x["池键"]: x for x in 说明.资源池列表()}[池]
    详 = 资源.一条(池)
    assert int(行["启用"]) == int(详["启用"]) == 0, "收尾列表灯与详情灯不一致"
    assert 行.get("可申领") is False
    ok = False
    try:
        租约.申领({"池键": 池, "租户": "race-team", "立即生效": True})
        ok = True
    except ValueError:
        ok = False
    assert ok is False, "停用池在并发收尾后仍放行申领"
