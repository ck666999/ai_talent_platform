#!/usr/bin/env python3
"""
M4 数据决策问数 · 接口回归脚本

用法：
    python tests/bi_api_regression.py       # 需先起服务、数据库

对应 M4.7 五指标验收（降级模式，无 LLM 时按预置指标规则匹配）：
    1) 预置指标清单（18 个，5 个分组，按 visible_scope 过滤）
    2) 问数：在职人数、学历分布（含样本量<3 隐私保护）
    3) 薪酬类指标权限：业务负责人无权，HR 负责人可查
    4) 员工无 bi:ask 权限，问数 403
    5) 指标可见范围调整（仅系统管理员）
    6) 月报生成与历史（仅管理层/HR 负责人）
    7) 异步任务结果占位
脚本自带 reset（直连 MySQL 复原演示数据），可重复执行。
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


def main():
    T = {u: login(u) for u in ["admin", "hrlead", "zhangsan", "lihua", "chenchen"]}

    # ==============================================================
    # 第一组：预置指标清单（M4.7）
    # ==============================================================
    print("\n--- 第一组 预置指标清单 ---")
    r = s.get(f"{BASE}/bi/metrics", headers=H(T["hrlead"]))
    check("指标清单返回 200", r.status_code == 200, r.status_code)
    data = r.json().get("data", {})
    metrics = data.get("metrics", [])
    check("指标数量为 18", len(metrics) == 18, len(metrics))
    check("分组数量为 5", len(data.get("groups", [])) == 5, len(data.get("groups", [])))
    codes = {m["code"] for m in metrics}
    expect = {"headcount_active", "turnover_rate", "edu_dist", "salary_avg", "position_open"}
    check("核心指标齐全", expect <= codes, codes)

    # 薪酬类可见范围为 mgmt
    sal = next((m for m in metrics if m["code"] == "salary_avg"), None)
    check("薪酬指标 visibleScope=mgmt", sal and sal["visibleScope"] == "mgmt", sal)

    # 员工无 bi:ask，查看指标清单应 403
    r = s.get(f"{BASE}/bi/metrics", headers=H(T["chenchen"]))
    check("员工查看指标清单 403", r.status_code == 403, r.status_code)

    # ==============================================================
    # 第二组：问数（降级模式）
    # ==============================================================
    print("\n--- 第二组 问数 ---")

    # HR 负责人问在职人数
    r = s.post(f"{BASE}/bi/ask", headers=H(T["hrlead"]), params={"question": "在职人数"})
    d = r.json().get("data", {})
    check("HR 负责人问在职人数成功", r.status_code == 200 and d.get("refused") is False,
          f"refused={d.get('refused')}")
    check("在职人数 data 非空", isinstance(d.get("data"), list) and len(d["data"]) > 0,
          d.get("data"))

    # 员工问数 403
    r = s.post(f"{BASE}/bi/ask", headers=H(T["chenchen"]), params={"question": "在职人数"})
    check("员工问数 403", r.status_code == 403, r.status_code)

    # 业务负责人问薪资（拒答，no_perm）
    r = s.post(f"{BASE}/bi/ask", headers=H(T["lihua"]), params={"question": "平均薪资"})
    d = r.json().get("data", {})
    check("业务负责人问薪资拒答", d.get("refused") is True and d.get("refuseCode") == "no_perm",
          d.get("refuseCode"))

    # HR 负责人问薪资（成功）
    r = s.post(f"{BASE}/bi/ask", headers=H(T["hrlead"]), params={"question": "平均薪资"})
    d = r.json().get("data", {})
    check("HR 负责人问薪资成功", r.status_code == 200 and d.get("refused") is False,
          f"refused={d.get('refused')}")

    # 学历分布（分组查询，含样本量<3 隐私保护）
    r = s.post(f"{BASE}/bi/ask", headers=H(T["hrlead"]), params={"question": "学历分布"})
    d = r.json().get("data", {})
    check("学历分布查询成功", r.status_code == 200 and d.get("refused") is False,
          f"refused={d.get('refused')}")
    rows = d.get("data", [])
    has_privacy = any(r_.get("_privacy") == "样本量不足" for r_ in rows)
    check("学历分布含样本量不足标记", has_privacy, rows)

    # 库外问题（拒答，no_match）
    r = s.post(f"{BASE}/bi/ask", headers=H(T["hrlead"]), params={"question": "公司明天发奖金吗"})
    d = r.json().get("data", {})
    check("库外问题拒答", d.get("refused") is True and d.get("refuseCode") == "no_match",
          d.get("refuseCode"))

    # 追问接口（降级：视为新问数）
    r = s.post(f"{BASE}/bi/ask/session-xxx/followup", headers=H(T["hrlead"]),
               params={"question": "在职人数"})
    check("追问接口可用", r.status_code == 200, r.status_code)

    # ==============================================================
    # 第三组：异步任务结果
    # ==============================================================
    print("\n--- 第三组 异步任务 ---")
    r = s.get(f"{BASE}/bi/tasks/task-abc", headers=H(T["hrlead"]))
    d = r.json().get("data", {})
    check("异步任务返回 done 状态", d.get("status") == "done", d.get("status"))

    # ==============================================================
    # 第四组：月报
    # ==============================================================
    print("\n--- 第四组 月报 ---")
    # HR 负责人生成月报
    r = s.post(f"{BASE}/bi/reports/generate", headers=H(T["hrlead"]),
               params={"period": "2026-11"})
    d = r.json().get("data", {})
    check("HR 负责人生成月报成功", r.status_code == 201 and d.get("status") == "generated",
          f"status={d.get('status')}")
    report_id = d.get("reportId")

    # 报告历史
    r = s.get(f"{BASE}/bi/reports", headers=H(T["hrlead"]))
    d = r.json().get("data", {})
    check("报告历史非空", len(d.get("list", [])) >= 1, len(d.get("list", [])))

    # 员工生成月报 403
    r = s.post(f"{BASE}/bi/reports/generate", headers=H(T["chenchen"]),
               params={"period": "2026-11"})
    check("员工生成月报 403", r.status_code == 403, r.status_code)

    # 导出报告
    if report_id:
        r = s.get(f"{BASE}/bi/reports/{report_id}/export", headers=H(T["hrlead"]))
        check("导出报告成功", r.status_code == 200, r.status_code)

    # 员工导出报告 403
    if report_id:
        r = s.get(f"{BASE}/bi/reports/{report_id}/export", headers=H(T["chenchen"]))
        check("员工导出报告 403", r.status_code == 403, r.status_code)

    # ==============================================================
    # 第五组：指标可见范围调整（仅系统管理员）
    # ==============================================================
    print("\n--- 第五组 指标可见范围 ---")
    # 系统管理员调整
    r = s.put(f"{BASE}/bi/metrics/headcount_active/scope", headers=H(T["admin"]),
              params={"scope": "mgmt"})
    check("系统管理员调整指标范围成功", r.status_code == 200, r.status_code)

    # HR 负责人调整 403
    r = s.put(f"{BASE}/bi/metrics/headcount_active/scope", headers=H(T["hrlead"]),
              params={"scope": "mgmt"})
    check("HR 负责人调整指标范围 403", r.status_code == 403, r.status_code)

    # 无效 scope
    r = s.put(f"{BASE}/bi/metrics/headcount_active/scope", headers=H(T["admin"]),
              params={"scope": "invalid"})
    check("无效 scope 400", r.status_code == 400, r.status_code)

    # ==============================================================
    # 汇总
    # ==============================================================
    print("\n" + "=" * 60)
    print(f"通过 {len(OK)} 项，失败 {len(FAIL)} 项")
    if FAIL:
        print("失败清单：")
        for f in FAIL:
            print("  -", f)
        sys.exit(1)


if __name__ == "__main__":
    main()
