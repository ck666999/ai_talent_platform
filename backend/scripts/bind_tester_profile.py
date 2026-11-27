# -*- coding: utf-8 -*-
"""
测试账号(1435)档案绑定与授权脚本（幂等 / 可一键回滚）

背景：
  通过「用户与角色 → 新建用户」创建的账号不带档案（sys_user.profile_id=NULL），
  permission_context.py:145-148 对 self 范围且无档案的账号强制返回空集，
  导致工作台/人才档案/待办/匹配均显示空态。本脚本为本地测试账号补齐档案与权限。

设计原则：
  1. 只针对固定账号 TESTER_USER_ID=1435，不碰任何其他账号与内置角色。
  2. 档案用 source_batch=TESTER_BATCH + name 前缀标记，扩展角色用 TESTER_ROLE_CODE 标记，
     --clean 按这两个标记精确清理，可安全回滚到运行前状态。
  3. 绝不修改内置角色 employee / hr_lead / sys_admin 及其权限，不影响其他账号。
  4. 扩展角色只含 match:compute + kb:read 两项，且不建 sys_data_scope 行，
     保持权限上下文 scope=self（取最宽规则，employee 的 self 不会被放大）。
  5. 全程单事务，任何异常整体回滚。

用法（在 backend/ 目录执行）：
  python scripts/bind_tester_profile.py            # 幂等重建（先精确清理再插入）
  python scripts/bind_tester_profile.py --clean    # 只清理，恢复原始状态
  python scripts/bind_tester_profile.py --stats    # 只读打印当前绑定/授权状态

回滚目标值（运行前该账号的原始状态，来自 2026-11-27 核查）：
  sys_user.profile_id = NULL, sys_user.dept_id = NULL
  无扩展角色、无档案。
"""
import argparse
import sys
from pathlib import Path

import pymysql

TESTER_USER_ID = 1435
TESTER_USERNAME = "测试账号"
TESTER_BATCH = "TESTER_PROFILE_1435"
TESTER_ROLE_CODE = "tester_ext"
TESTER_ROLE_NAME = "测试账号扩展权限"
GRANT_PERMS = ("match:compute", "kb:read")

# 运行前的原始值（--clean 精确恢复）
ORIGINAL_PROFILE_ID = None
ORIGINAL_DEPT_ID = None

DEPT_ID = 2  # 技术部


def load_db_config() -> dict:
    p = Path(__file__).resolve().parent.parent / ".env"
    env = {}
    for ln in p.read_text(encoding="utf-8").splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("#") or "=" not in ln:
            continue
        k, _, v = ln.partition("=")
        env[k.strip()] = v.strip()
    return {
        "host": env["MYSQL_HOST"],
        "port": int(env["MYSQL_PORT"]),
        "user": env["MYSQL_USER"],
        "password": env["MYSQL_PASSWORD"],
        "database": env["MYSQL_DB"],
        "charset": "utf8mb4",
        "autocommit": False,
    }


def _find_profile_ids(cur):
    cur.execute("SELECT id FROM talent_profile WHERE source_batch=%s", (TESTER_BATCH,))
    return [r[0] for r in cur.fetchall()]


def _find_role_id(cur):
    cur.execute("SELECT id FROM sys_role WHERE code=%s", (TESTER_ROLE_CODE,))
    row = cur.fetchone()
    return row[0] if row else None


def clean(cur) -> dict:
    result = {"profiles": 0, "skills": 0, "edus": 0, "works": 0, "role": 0, "links": 0}

    # 1) 清理扩展角色与授权（只针对测试账号，不碰 employee 内置角色）
    role_id = _find_role_id(cur)
    if role_id is not None:
        cur.execute("DELETE FROM sys_user_role WHERE user_id=%s AND role_id=%s", (TESTER_USER_ID, role_id))
        result["links"] += cur.rowcount
        cur.execute("DELETE FROM sys_role_perm WHERE role_id=%s", (role_id,))
        cur.execute("DELETE FROM sys_data_scope WHERE role_id=%s", (role_id,))
        cur.execute("DELETE FROM sys_role WHERE id=%s", (role_id,))
        result["role"] = 1

    # 2) 清理档案及子表
    profile_ids = _find_profile_ids(cur)
    if profile_ids:
        ph = ",".join(["%s"] * len(profile_ids))
        pa = tuple(profile_ids)
        for table, key in (("talent_skill", "skills"), ("talent_edu", "edus"), ("talent_work_exp", "works")):
            cur.execute(f"DELETE FROM {table} WHERE profile_id IN ({ph})", pa)
            result[key] = cur.rowcount
        cur.execute(f"DELETE FROM talent_profile WHERE id IN ({ph})", pa)
        result["profiles"] = cur.rowcount

    # 3) 恢复账号原始绑定（仅当 profile_id 指向本脚本清理的档案，或已是目标账号）
    cur.execute("SELECT profile_id, dept_id FROM sys_user WHERE id=%s", (TESTER_USER_ID,))
    row = cur.fetchone()
    if row:
        pid, did = row
        # 若档案已不存在（刚被清理）或本就是本脚本标记的档案，恢复原值
        safe_to_restore = True
        if pid is not None:
            cur.execute("SELECT COUNT(*) FROM talent_profile WHERE id=%s", (pid,))
            safe_to_restore = cur.fetchone()[0] == 0
        if safe_to_restore and (pid != ORIGINAL_PROFILE_ID or did != ORIGINAL_DEPT_ID):
            cur.execute(
                "UPDATE sys_user SET profile_id=%s, dept_id=%s WHERE id=%s",
                (ORIGINAL_PROFILE_ID, ORIGINAL_DEPT_ID, TESTER_USER_ID),
            )
    return result


def _insert_profile(cur) -> int:
    cur.execute(
        """INSERT INTO talent_profile
           (tenant_id, subject_type, status, name, phone, email, city, highest_edu, major, grad_month,
            has_work_exp, work_years, latest_company, latest_position, industry,
            expect_position, expect_city, source_batch, parse_confidence, data_completeness,
            dept_id, version, created_by, updated_by)
           VALUES (1, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 0, %s, %s)""",
        (
            "employee", "active", "陈", "13800001435", "tester1435@example.com", "深圳",
            "本科", "计算机科学与技术", "2021-06",
            1, 5.5, "某某科技有限公司", "后端工程师", "互联网",
            "高级后端工程师", "深圳", TESTER_BATCH, 0.900, 0.850,
            DEPT_ID, TESTER_USER_ID, TESTER_USER_ID,
        ),
    )
    return cur.lastrowid


def _insert_relations(cur, pid):
    cur.executemany(
        "INSERT INTO talent_skill (profile_id, skill_name, level, years, source) VALUES (%s,%s,%s,%s,%s)",
        [
            (pid, "Java", "熟练", 5.0, "manual"),
            (pid, "Python", "掌握", 4.0, "manual"),
            (pid, "MySQL", "熟练", 5.0, "manual"),
        ],
    )
    cur.execute(
        """INSERT INTO talent_edu (profile_id, school, major, degree, start_month, end_month, is_full_time)
           VALUES (%s,%s,%s,%s,%s,%s,1)""",
        (pid, "某大学", "计算机科学与技术", "本科", "2017-09", "2021-06"),
    )
    cur.execute(
        """INSERT INTO talent_work_exp
           (profile_id, company, position, industry, start_month, end_month, is_current, description, sort_no)
           VALUES (%s,%s,%s,%s,%s,%s,1,%s,1)""",
        (pid, "某某科技有限公司", "后端工程师", "互联网", "2021-07", None,
         "负责核心服务开发与维护"),
    )


def _insert_role_and_grant(cur):
    cur.execute(
        """INSERT INTO sys_role (tenant_id, code, name, description, is_builtin)
           VALUES (1, %s, %s, %s, 0)""",
        (TESTER_ROLE_CODE, TESTER_ROLE_NAME, "仅绑定测试账号(1435)：执行匹配 + 查看文档，scope 保持 self"),
    )
    role_id = cur.lastrowid
    for code in GRANT_PERMS:
        cur.execute("SELECT id FROM sys_permission WHERE code=%s", (code,))
        row = cur.fetchone()
        if row is None:
            raise RuntimeError(f"权限码不存在: {code}")
        cur.execute("INSERT INTO sys_role_perm (role_id, perm_id) VALUES (%s,%s)", (role_id, row[0]))
    cur.execute("INSERT INTO sys_user_role (user_id, role_id) VALUES (%s,%s)", (TESTER_USER_ID, role_id))
    return role_id


def build(cur) -> dict:
    pid = _insert_profile(cur)
    _insert_relations(cur, pid)
    cur.execute(
        "UPDATE sys_user SET profile_id=%s, dept_id=%s WHERE id=%s",
        (pid, DEPT_ID, TESTER_USER_ID),
    )
    if cur.rowcount != 1:
        raise RuntimeError(f"测试账号 {TESTER_USER_ID} 不存在")
    role_id = _insert_role_and_grant(cur)
    return {"profile_id": pid, "role_id": role_id, "granted": list(GRANT_PERMS)}


def stats(cur) -> dict:
    cur.execute("SELECT id, username, profile_id, dept_id, status FROM sys_user WHERE id=%s", (TESTER_USER_ID,))
    user = cur.fetchone()
    profiles = _find_profile_ids(cur)
    detail = {}
    if profiles:
        ph = ",".join(["%s"] * len(profiles))
        pa = tuple(profiles)
        cur.execute(f"SELECT id, name, subject_type, status, dept_id, source_batch FROM talent_profile WHERE id IN ({ph})", pa)
        detail["profiles"] = cur.fetchall()
        for table, key in (("talent_skill", "skills"), ("talent_edu", "edus"), ("talent_work_exp", "works")):
            cur.execute(f"SELECT COUNT(*) FROM {table} WHERE profile_id IN ({ph})", pa)
            detail[key] = cur.fetchone()[0]
    role_id = _find_role_id(cur)
    perms = []
    if role_id is not None:
        cur.execute(
            """SELECT p.code FROM sys_role_perm rp JOIN sys_permission p ON p.id=rp.perm_id
               WHERE rp.role_id=%s ORDER BY p.code""",
            (role_id,),
        )
        perms = [r[0] for r in cur.fetchall()]
    return {"user": user, "role_id": role_id, "role_perms": perms, **detail}


def main():
    ap = argparse.ArgumentParser(description="测试账号(1435)档案绑定与授权（幂等/可回滚）")
    ap.add_argument("--clean", action="store_true", help="只清理，恢复原始状态")
    ap.add_argument("--stats", action="store_true", help="只读打印当前状态")
    args = ap.parse_args()

    conn = pymysql.connect(**load_db_config())
    try:
        with conn.cursor() as cur:
            if args.stats:
                s = stats(cur)
                print("=== 测试账号绑定状态 ===")
                print("sys_user:", s.get("user"))
                print("扩展角色 id:", s.get("role_id"), "权限:", s.get("role_perms"))
                print("档案:", s.get("profiles"))
                print("关联数据:", {k: s.get(k) for k in ("skills", "edus", "works")})
                return
            if args.clean:
                r = clean(cur)
                conn.commit()
                print("已清理:", r)
                return
            # 幂等：先精确清理旧数据，再插入
            clean(cur)
            r = build(cur)
            conn.commit()
            print("已完成:", r)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
