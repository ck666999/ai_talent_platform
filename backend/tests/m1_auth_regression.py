#!/usr/bin/env python3
"""
M1 权限审批流 · 接口回归脚本（2026-11-24 新增）

用法：
    python tests/m1_auth_regression.py      # 需先起服务与数据库

验收点：
    1) 提交申请：员工/HR专员/管理员均可（auth:apply 全员）
    2) 防重复：同人同角色存在 pending 时 409
    3) 审批通过：admin approve → status=approved + sys_user_role 落库（权限即时生效）
    4) 驳回：必填意见，缺意见 400；驳回后 sys_user_role 不变更
    5) 撤销：申请人本人可撤销 pending；非本人 403；已审批 409
    6) 权限层：employee 无 auth:approve → 审批接口 403
    7) 待办联动：pending 申请 → m1_perm/approve_auth 待办出现；审批后自动关闭
    8) 自审批拦截：不能审批本人提交的申请

脚本自带清理（删除本脚本产生的申请与授予角色），可重复执行。
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ.setdefault("NO_PROXY", "*")
os.environ.setdefault("no_proxy", "*")

import pymysql
import requests

BASE = "http://127.0.0.1:8011/api/v1"
OK, FAIL = [], []


def check(name, cond, detail=""):
    (OK if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  | " + str(detail)) if detail else ""))


def H(t):
    return {"Authorization": "Bearer " + t}


s = requests.Session()
s.trust_env = False


def login(u):
    r = s.post(f"{BASE}/auth/login", json={"username": u, "password": "demo1234"})
    return r.json()["data"]["access_token"]


def db():
    e = os.environ
    return pymysql.connect(
        host=e.get("MYSQL_HOST", "127.0.0.1"),
        port=int(e.get("MYSQL_PORT", 3307)),
        user=e.get("MYSQL_USER", "talent"), password=e.get("MYSQL_PASSWORD", "talent_dev_pwd"),
        database=e.get("MYSQL_DB", "talent_db"), charset="utf8mb4",
    )


def cleanup():
    """删除本脚本产物：测试用户（zhangsan/chenchen/admin）的全部申请单 + 误授予的角色。

    注意必须全量清测试用户的申请而不是按 reason 过滤：残留的 pending 申请
    会触发「同人同角色防重复 409」，让第一条用例连锁失败。
    """
    conn = db()
    cur = conn.cursor()
    cur.execute(
        "DELETE FROM auth_application WHERE applicant_user_id IN "
        "(SELECT id FROM sys_user WHERE username IN ('zhangsan','chenchen','admin'))"
    )
    # 回归中被 approve 授予的角色要撤掉（biz_lead 给 zhangsan/chenchen）
    cur.execute(
        "DELETE ur FROM sys_user_role ur JOIN sys_user u ON u.id=ur.user_id "
        "JOIN sys_role r ON r.id=ur.role_id "
        "WHERE r.code='biz_lead' AND u.username IN ('zhangsan','chenchen')"
    )
    conn.commit()
    conn.close()


def main():
    cleanup()
    T = {u: login(u) for u in ["admin", "hrlead", "zhangsan", "chenchen"]}

    # ---------- 1) 提交申请 ----------
    r = s.post(f"{BASE}/auth-applications", headers=H(T["zhangsan"]),
               json={"role_id": "891", "reason": "M1审批流回归：张三申请业务负责人"})
    d = r.json().get("data") or {}
    check("提交申请 200 且 pending", r.status_code == 200 and d.get("status") == "pending", r.text[:120])
    app_id = d.get("id")
    check("申请人/角色回显正确", d.get("applicantName") == "张三" and d.get("requestRoleCode") == "biz_lead", str(d)[:120])

    # ---------- 2) 防重复 ----------
    r = s.post(f"{BASE}/auth-applications", headers=H(T["zhangsan"]),
               json={"role_id": "891", "reason": "M1审批流回归：重复提交"})
    check("同人同角色 pending 防重复 409", r.status_code == 409, r.text[:120])

    # ---------- 3) 待办联动 ----------
    # 注：待办列表序列化不暴露 bizId（仅 jumpUrl 内部使用），用 source+bizType+标题匹配
    def find_auth_todo():
        r = s.get(f"{BASE}/todos?status=open&page=1&pageSize=50", headers=H(T["admin"]))
        return next((i for i in r.json()["data"]["list"]
                     if i.get("source") == "m1_perm" and i.get("bizType") == "approve_auth"
                     and "张三" in i.get("title", "")), None)

    todo = find_auth_todo()
    check("pending 申请派生 m1_perm 待办（admin 可见）", todo is not None)
    check("待办标题含申请人与角色", todo and "张三" in todo["title"] and "业务负责人" in todo["title"],
          todo["title"] if todo else "-")

    # ---------- 4) 权限层 ----------
    r = s.post(f"{BASE}/auth-applications/{app_id}/approve", headers=H(T["chenchen"]), json={})
    check("员工无 auth:approve 审批 403", r.status_code == 403, r.text[:100])

    # ---------- 5) 自审批拦截 ----------
    r = s.post(f"{BASE}/auth-applications", headers=H(T["admin"]),
               json={"role_id": "889", "reason": "M1审批流回归：管理员自申请（用于自审批拦截验证）"})
    self_id = (r.json().get("data") or {}).get("id")
    r = s.post(f"{BASE}/auth-applications/{self_id}/approve", headers=H(T["admin"]), json={})
    check("不能审批本人申请 403", r.status_code == 403, r.text[:100])
    # 清理这条自申请
    s.post(f"{BASE}/auth-applications/{self_id}/cancel", headers=H(T["admin"]))
    conn = db(); conn.cursor().execute("DELETE FROM auth_application WHERE id=%s", (self_id,)); conn.commit(); conn.close()

    # ---------- 6) 审批通过 + 生效 ----------
    r = s.post(f"{BASE}/auth-applications/{app_id}/approve", headers=H(T["hrlead"]), json={"opinion": "同意，市场部确有需要"})
    d = r.json().get("data") or {}
    check("审批通过 approved", r.status_code == 200 and d.get("status") == "approved", r.text[:150])
    check("审批人/意见/时间回显", d.get("approverName") == "赵敏" and d.get("decidedAt"), str(d)[:120])
    conn = db(); cur = conn.cursor()
    cur.execute(
        "SELECT COUNT(*) FROM sys_user_role ur JOIN sys_user u ON u.id=ur.user_id "
        "JOIN sys_role r ON r.id=ur.role_id WHERE u.username='zhangsan' AND r.code='biz_lead'")
    granted = cur.fetchone()[0]
    conn.close()
    check("sys_user_role 已授予 biz_lead", granted == 1, f"count={granted}")

    # 待办应自动关闭
    check("审批后待办自动关闭", find_auth_todo() is None)

    # 已审批再审批 → 409
    r = s.post(f"{BASE}/auth-applications/{app_id}/reject", headers=H(T["hrlead"]), json={"opinion": "x"})
    check("已审批不可重复处理 409", r.status_code == 409, r.text[:100])

    # ---------- 7) 驳回流程 ----------
    r = s.post(f"{BASE}/auth-applications", headers=H(T["chenchen"]),
               json={"role_id": "889", "reason": "M1审批流回归：陈晨申请 HR 负责人"})
    rid = (r.json().get("data") or {}).get("id")
    r = s.post(f"{BASE}/auth-applications/{rid}/reject", headers=H(T["hrlead"]), json={})
    check("驳回缺意见 400", r.status_code == 400, r.text[:100])
    r = s.post(f"{BASE}/auth-applications/{rid}/reject", headers=H(T["hrlead"]),
               json={"opinion": "当前编制不允许，先积累测评复核经验"})
    d = r.json().get("data") or {}
    check("驳回成功 rejected + 意见", r.status_code == 200 and d.get("status") == "rejected"
          and "编制" in (d.get("opinion") or ""), r.text[:150])
    conn = db(); cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM sys_user_role ur JOIN sys_user u ON u.id=ur.user_id "
                "JOIN sys_role r ON r.id=ur.role_id WHERE u.username='chenchen' AND r.code='hr_lead'")
    check("驳回后未授予角色", cur.fetchone()[0] == 0)
    conn.close()

    # ---------- 8) 撤销流程 ----------
    r = s.post(f"{BASE}/auth-applications", headers=H(T["chenchen"]),
               json={"role_id": "890", "reason": "M1审批流回归：陈晨申请 HR 专员（撤销用例）"})
    cid = (r.json().get("data") or {}).get("id")
    r = s.post(f"{BASE}/auth-applications/{cid}/cancel", headers=H(T["zhangsan"]))
    check("非本人撤销 403", r.status_code == 403, r.text[:100])
    r = s.post(f"{BASE}/auth-applications/{cid}/cancel", headers=H(T["chenchen"]))
    d = r.json().get("data") or {}
    check("本人撤销 cancelled", r.status_code == 200 and d.get("status") == "cancelled", r.text[:120])
    r = s.post(f"{BASE}/auth-applications/{cid}/cancel", headers=H(T["chenchen"]))
    check("已撤销再撤销 409", r.status_code == 409, r.text[:100])

    # ---------- 9) 列表 ----------
    r = s.get(f"{BASE}/auth-applications?scope=all&status=approved", headers=H(T["hrlead"]))
    lst = (r.json().get("data") or {}).get("list") or []
    check("审批视图 scope=all 列表含已审批单", any(x["id"] == str(app_id) for x in lst), f"total={len(lst)}")
    r = s.get(f"{BASE}/auth-applications?scope=mine", headers=H(T["chenchen"]))
    mine = (r.json().get("data") or {}).get("list") or []
    check("本人视图 scope=mine 只含自己", mine and all(x["applicantName"] == "陈晨" for x in mine), f"total={len(mine)}")

    # ---------- 清理并汇总 ----------
    cleanup()
    print(f"\n{'='*50}\n{len(OK)} PASS / {len(FAIL)} FAIL")
    if FAIL:
        print("失败项：", FAIL)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
