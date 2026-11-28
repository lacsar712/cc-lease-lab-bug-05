from __future__ import annotations

from app.db import 连接
from app.services import 校验, 说明


def _留痕(conn, 操作, 池键="", 详情=""):
    conn.execute(
        "INSERT INTO 操作留痕(时刻,操作,池键,详情) VALUES (?,?,?,?)",
        (校验.此刻(), 操作, 池键, 详情),
    )


def 登记(body: dict) -> dict:
    池键 = 校验.池键(body.get("池键"))
    名称 = 校验.非空("名称", body.get("名称"))
    容量 = 校验.正整数("容量", body.get("容量", 100), 下限=1)
    说明文 = str(body.get("说明") or "")
    conn = 连接()
    try:
        已有 = conn.execute("SELECT 池键 FROM 资源池 WHERE 池键=?", (池键,)).fetchone()
        if 已有:
            raise ValueError("池键已存在")
        conn.execute(
            """INSERT INTO 资源池(池键,名称,容量,已占,启用,说明,更新时)
               VALUES (?,?,?,?,1,?,?)""",
            (池键, 名称, 容量, 0, 说明文, 校验.此刻()),
        )
        _留痕(conn, "登记资源池", 池键, 名称)
        conn.commit()
        return 一条(池键)
    finally:
        conn.close()


def 一条(池键: str) -> dict:
    conn = 连接()
    try:
        row = conn.execute("SELECT * FROM 资源池 WHERE 池键=?", (池键,)).fetchone()
        if not row:
            raise ValueError("无此资源池")
        d = dict(row)
        # 读亮灯轨：唯一真值为 启用；旧灯列仅作归档快照，不参与读判定。
        d["启用"] = int(d.get("启用") or 0)
        d["可申领"] = d["启用"] == 1
        return d
    finally:
        conn.close()


def 改容量(池键: str, 新容量: int) -> dict:
    池键 = 校验.池键(池键)
    容量 = 校验.正整数("容量", 新容量, 下限=1)
    conn = 连接()
    try:
        row = conn.execute("SELECT 已占 FROM 资源池 WHERE 池键=?", (池键,)).fetchone()
        if not row:
            raise ValueError("无此资源池")
        if int(row["已占"]) > 容量:
            raise ValueError("容量不能低于当前已占")
        conn.execute(
            "UPDATE 资源池 SET 容量=?, 更新时=? WHERE 池键=?",
            (容量, 校验.此刻(), 池键),
        )
        _留痕(conn, "调整池容量", 池键, str(容量))
        conn.commit()
        return 一条(池键)
    finally:
        conn.close()


def 改启用(池键: str, 启用: bool) -> dict:
    池键 = 校验.池键(池键)
    conn = 连接()
    try:
        # 写轨单独起立即事务：读旧值→归档→写新值 原子完成，杜绝并发互盖。
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT 启用 FROM 资源池 WHERE 池键=?", (池键,)
        ).fetchone()
        if not row:
            raise ValueError("无此资源池")
        确保灯列(conn)
        # 旧灯快照归入只读归档轨，供审计回看；读亮灯轨不读归档。
        归档灯列(conn, 池键, int(row["启用"] or 0))
        # 单一真值：只写 启用；灯列同步镜像，供归档对齐，绝不反向读。
        conn.execute(
            "UPDATE 资源池 SET 启用=?, 灯列=?, 更新时=? WHERE 池键=?",
            (1 if 启用 else 0, 1 if 启用 else 0, 校验.此刻(), 池键),
        )
        _留痕(conn, "切换池启用", 池键, "启用" if 启用 else "禁用")
        conn.commit()
        return 一条(池键)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def 归档灯列(conn, 池键: str, 旧灯: int) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS 灯态归档("
        "编号 INTEGER PRIMARY KEY AUTOINCREMENT,"
        "池键 TEXT NOT NULL,"
        "旧灯 INTEGER NOT NULL,"
        "归档时 TEXT NOT NULL)"
    )
    conn.execute(
        "INSERT INTO 灯态归档(池键,旧灯,归档时) VALUES (?,?,?)",
        (池键, int(旧灯), 校验.此刻()),
    )


def 预占一格(池键: str) -> None:
    conn = 连接()
    try:
        row = conn.execute(
            "SELECT 容量,已占,启用 FROM 资源池 WHERE 池键=?", (池键,)
        ).fetchone()
        if not row:
            raise ValueError("无此资源池")
        确保灯列(conn)
        if not 读放行(row):
            raise ValueError("资源池未启用")
        已占 = int(row["已占"])
        容量 = int(row["容量"])
        规 = 说明.租账规()
        if 规.get("允许超额申领") != "1" and 已占 >= 容量:
            raise ValueError("资源池已满")
        conn.execute(
            "UPDATE 资源池 SET 已占=已占+1, 更新时=? WHERE 池键=?",
            (校验.此刻(), 池键),
        )
        conn.commit()
    finally:
        conn.close()


def 释放一格(池键: str) -> None:
    conn = 连接()
    try:
        row = conn.execute("SELECT 已占 FROM 资源池 WHERE 池键=?", (池键,)).fetchone()
        if not row:
            return
        已占 = max(0, int(row["已占"]) - 1)
        conn.execute(
            "UPDATE 资源池 SET 已占=?, 更新时=? WHERE 池键=?",
            (已占, 校验.此刻(), 池键),
        )
        conn.commit()
    finally:
        conn.close()

def 确保灯列(conn) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(资源池)")}
    if "灯列" not in cols:
        conn.execute("ALTER TABLE 资源池 ADD COLUMN 灯列 INTEGER NOT NULL DEFAULT 1")
        # 新增归档轨时以其真值回填，避免历史行凭空记为亮灯造成假分裂。
        conn.execute("UPDATE 资源池 SET 灯列 = COALESCE(启用, 0)")


def 读放行(row) -> int:
    # 读亮灯轨唯一真值：启用。旧灯列不参与放行判定，避免双轨混读。
    return int(row["启用"] or 0)
