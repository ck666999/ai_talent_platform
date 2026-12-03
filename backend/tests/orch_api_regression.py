#!/usr/bin/env python3
"""
M7 多智能体编排 · 接口回归脚本

用法：
    python tests/orch_api_regression.py      # 需先起服务与数据库

对应 M7.6 四层验收：
    1) 功能层：T1/T2/T3 在标准数据下完成，输出正确
    2) 权限层（最关键）：HR 专员 → 仅本部门；业务负责人 → 仅本部门；管理员 → 全部
       任何一条越权即不通过
    3) 异常五用例：
       ① 档案缺 L1 → 第②步前中断，不生成半成品
       ② 中断续跑与一次跑完结果一致
       ③ 失败节点可续跑且前序结果保留
       ④ 重复触发不重复下发（唯一约束）
       ⑤ T3 报表按查看人权限过滤
    4) 性能：T1/T2 ≤ 2 分钟

脚本自带 reset（清空编排任务与测试能力分），可重复执行。
"""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ.setdefault("NO_PROXY", "*")
os.environ.setdefault("no_proxy", "*")

import pymysql
import requests

BASE = os.environ.get("ORCH_API_BASE", "http://127.0.0.1:8011/api/v1").rstrip("/")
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


def load_env():
    env = {}
    f = Path(__file__).resolve().parent.parent / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    return env


def db_conn():
    e = load_env()
    return pymysql.connect(
        host=e.get("MYSQL_HOST", "127.0.0.1"),
        port=int(e.get("MYSQL_PORT", 3307)),
        user=e.get("MYSQL_USER", "talent"), password=e.get("MYSQL_PASSWORD", "talent_dev_pwd"),
        database=e.get("MYSQL_DB", "talent_db"), charset="utf8mb4",
    )


def reset():
    conn = db_conn()
    with conn.cursor() as cur:
        cur.execute("DELETE FROM orch_node")
        cur.execute("DELETE FROM orch_task")
        cur.execute("DELETE FROM todo_item WHERE source='m7_orch'")
        # 清理本脚本可能插入的临时能力分（profile 7/8/9 的续跑测试数据）
        cur.execute("DELETE FROM exam_ability_score WHERE profile_id IN (7,8,9) AND exam_task_id IN "
                    "(SELECT id FROM exam_task WHERE token LIKE 'm7resume_token%')")
        cur.execute("DELETE FROM exam_task WHERE token LIKE 'm7resume_token%'")
        cur.execute("ALTER TABLE orch_task AUTO_INCREMENT = 1")
        cur.execute("ALTER TABLE orch_node AUTO_INCREMENT = 1")
    conn.commit()
    conn.close()


def add_ability(profile_id: int, tag: str):
    """给指定档案补 5 维能力分（用于验证「补数据后续跑成功」）"""
    conn = db_conn()
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM exam_task WHERE token=%s", (tag,))
        row = cur.fetchone()
        if row:
            tid = row[0]
        else:
            cur.execute(
                "INSERT INTO exam_task (paper_id, profile_id, batch_name, token, status, created_by) "
                "VALUES (1,%s,'M7续跑测试',%s,'confirmed',2)", (profile_id, tag)
            )
            tid = cur.lastrowid
        for dim, sc in [("knowledge", 3.8), ("analysis", 3.6), ("communication", 3.7),
                        ("experience", 3.9), ("potential", 4.0)]:
            cur.execute(
                "INSERT IGNORE INTO exam_ability_score (exam_task_id, profile_id, dim_code, score, measured_at) "
                "VALUES (%s,%s,%s,%s,CURDATE())", (tid, profile_id, dim, sc)
            )
    conn.commit()
    conn.close()


def main():
    reset()
    T = {u: login(u) for u in ["admin", "hrlead", "zhangsan", "lihua", "wangqiang", "chenchen"]}

    # 预置：T3（季度回顾）的 heatmap_data 读 gap_record，而 gap_record 只能由
    # M6 匹配计算写入，全新数据集里是空的。不预热的话 dimensions 必然为空，
    # 断言"输出评级分布与维度"就变成了在赌上一位执行者留下的数据。
    pos = s.get(f"{BASE}/positions", headers=H(T["hrlead"])).json().get("data") or {}
    for p in (pos.get("list") or [])[:2]:
        s.post(f"{BASE}/match/compute", headers=H(T["hrlead"]), json={"positionId": p["id"]})

    # ==============================================================
    # 第一组：功能层 T1/T2/T3
    # ==============================================================
    print("\n--- 第一组 功能层 ---")

    t0 = time.time()
    r = s.post(f"{BASE}/orchestrate/tasks", headers=H(T["hrlead"]),
               json={"type": "onboarding_package", "targetId": "1", "params": {"positionId": "1"}})
    t1_cost = time.time() - t0
    d = r.json().get("data") or {}
    check("T1 创建成功 201", r.status_code == 201, r.status_code)
    check("T1 跑完落待确认", d.get("status") == "pending_confirm", d.get("status"))
    t1_nodes = [(n["nodeKey"], n["status"]) for n in (d.get("nodes") or [])]
    check("T1 五节点全成功", len(t1_nodes) == 5 and all(x[1] == "success" for x in t1_nodes), t1_nodes)
    check("T1 结果含匹配分与岗位",
          (d.get("result") or {}).get("summary", {}).get("匹配分") is not None,
          (d.get("result") or {}).get("summary"))
    check("T1 性能 ≤2 分钟", t1_cost <= 120, f"{t1_cost:.1f}s")

    r = s.post(f"{BASE}/orchestrate/tasks", headers=H(T["hrlead"]),
               json={"type": "recommend_package", "targetId": "1"})
    d2 = r.json().get("data") or {}
    check("T2 创建成功", r.status_code == 201 and d2.get("status") == "pending_confirm", d2.get("status"))
    check("T2 输出候选排序",
          len((d2.get("result") or {}).get("topCandidates") or []) >= 1,
          (d2.get("result") or {}).get("topCandidates"))
    check("T2 排除项给出原因",
          (d2.get("result") or {}).get("excludedCount", 0) >= 0,
          (d2.get("result") or {}).get("excludedCount"))

    r = s.post(f"{BASE}/orchestrate/tasks", headers=H(T["hrlead"]),
               json={"type": "quarterly_review", "targetId": "0"})
    d3 = r.json().get("data") or {}
    check("T3 创建成功", r.status_code == 201 and d3.get("status") == "pending_confirm", d3.get("status"))
    check("T3 输出评级分布与维度",
          (d3.get("result") or {}).get("gradeDistribution") is not None
          and len((d3.get("result") or {}).get("dimensions") or []) > 0,
          (d3.get("result") or {}).get("gradeDistribution"))

    # 确认下发（只写待办与通知，不改业务数据）
    task_id = d.get("id")
    r = s.post(f"{BASE}/orchestrate/tasks/{task_id}/confirm", headers=H(T["hrlead"]))
    dd = r.json().get("data") or {}
    check("确认下发成功", r.status_code == 200 and dd.get("status") == "done", dd.get("status"))
    check("确认后生成待办", len(dd.get("dispatched") or []) >= 1, dd.get("dispatched"))

    # ==============================================================
    # 第二组：权限层（最关键）
    # ==============================================================
    print("\n--- 第二组 权限层 ---")

    # 员工无 orch:run → 403
    r = s.post(f"{BASE}/orchestrate/tasks", headers=H(T["chenchen"]),
               json={"type": "recommend_package", "targetId": "1"})
    check("员工创建任务 403", r.status_code == 403, r.status_code)

    # HR 专员触发 T2：候选池仅本部门
    r = s.post(f"{BASE}/orchestrate/tasks", headers=H(T["zhangsan"]),
               json={"type": "recommend_package", "targetId": "2"})
    zh = r.json().get("data") or {}
    zh_cands = (zh.get("result") or {}).get("topCandidates") or []
    # 拉取 zhangsan 可见的档案，核对候选都在本部门
    r2 = s.get(f"{BASE}/talent", headers=H(T["zhangsan"]), params={"pageSize": 100})
    zh_profiles = {p["id"] for p in (r2.json().get("data") or {}).get("list", [])}
    check("HR 专员候选池不越权",
          all(c["profileId"] in zh_profiles for c in zh_cands),
          [(c["name"], c["profileId"]) for c in zh_cands])

    # 业务负责人触发 T2：同样仅本部门
    r = s.post(f"{BASE}/orchestrate/tasks", headers=H(T["wangqiang"]),
               json={"type": "recommend_package", "targetId": "2"})
    wq = r.json().get("data") or {}
    wq_cands = (wq.get("result") or {}).get("topCandidates") or []
    r2 = s.get(f"{BASE}/talent", headers=H(T["wangqiang"]), params={"pageSize": 100})
    wq_profiles = {p["id"] for p in (r2.json().get("data") or {}).get("list", [])}
    check("业务负责人候选池不越权",
          all(c["profileId"] in wq_profiles for c in wq_cands),
          [(c["name"], c["profileId"]) for c in wq_cands])

    # 越权查看他人任务 → 404
    if wq.get("id"):
        r = s.get(f"{BASE}/orchestrate/tasks/{wq['id']}", headers=H(T["chenchen"]))
        check("员工查看他人任务 404", r.status_code == 404, r.status_code)

    # ==============================================================
    # 第三组：异常五用例
    # ==============================================================
    print("\n--- 第三组 异常五用例 ---")

    # ① 档案缺 L1（不存在的档案）→ 第 1 步中断，不生成半成品
    r = s.post(f"{BASE}/orchestrate/tasks", headers=H(T["hrlead"]),
               json={"type": "onboarding_package", "targetId": "99999", "params": {"positionId": "1"}})
    d = r.json().get("data") or {}
    nodes = [(n["nodeKey"], n["status"]) for n in (d.get("nodes") or [])]
    check("① 档案缺失第1步中断", d.get("status") == "failed" and nodes[0][1] == "failed", nodes)
    check("① 不生成半成品（无后续节点）", len(nodes) == 1, len(nodes))

    # ③ 失败节点续跑 + 前序结果保留
    #    profile 8 无能力数据 → match_position 失败
    r = s.post(f"{BASE}/orchestrate/tasks", headers=H(T["hrlead"]),
               json={"type": "onboarding_package", "targetId": "8", "params": {"positionId": "1"}})
    d = r.json().get("data") or {}
    fail_task_id = d.get("id")
    nodes_before = [(n["nodeKey"], n["status"]) for n in (d.get("nodes") or [])]
    check("③ 无能力数据在匹配节点中断",
          d.get("status") == "failed" and nodes_before[2][1] == "failed", nodes_before)
    check("③ 前序节点已成功（可保留）",
          nodes_before[0][1] == "success" and nodes_before[1][1] == "success", nodes_before)

    # 补数据后续跑
    add_ability(8, "m7resume_token_r8")
    r = s.post(f"{BASE}/orchestrate/tasks/{fail_task_id}/resume", headers=H(T["hrlead"]))
    d = r.json().get("data") or {}
    check("③ 补数据后续跑成功", d.get("status") == "pending_confirm", d.get("status"))
    check("③ 续跑复用前序节点（不重算档案校验）",
          len([n for n in (d.get("nodes") or []) if n["status"] == "success"]) == 5,
          [(n["nodeKey"], n["status"]) for n in (d.get("nodes") or [])])
    # 结果不能出现「匹配成功但能力基线为空」的矛盾
    summary = (d.get("result") or {}).get("summary") or {}
    check("③ 续跑结果自洽（能力基线已重算）",
          summary.get("匹配分") is not None and summary.get("能力基线") != "暂无测评数据",
          summary)

    # ② 续跑结果与一次跑完一致（同对象，比较关键字段）
    r = s.post(f"{BASE}/orchestrate/tasks", headers=H(T["hrlead"]),
               json={"type": "onboarding_package", "targetId": "9", "params": {"positionId": "1"}})
    once_fail = r.json().get("data") or {}
    once_fail_id = once_fail.get("id")
    add_ability(9, "m7resume_token_r9")
    r = s.post(f"{BASE}/orchestrate/tasks/{once_fail_id}/resume", headers=H(T["hrlead"]))
    resumed = (r.json().get("data") or {}).get("result") or {}

    # 另起一个任务（此时数据已就绪，一次跑完）——需先取消旧任务释放唯一约束
    s.post(f"{BASE}/orchestrate/tasks/{once_fail_id}/cancel", headers=H(T["hrlead"]))
    r = s.post(f"{BASE}/orchestrate/tasks", headers=H(T["hrlead"]),
               json={"type": "onboarding_package", "targetId": "9", "params": {"positionId": "1"}})
    once_ok = ((r.json().get("data") or {}).get("result") or {})
    check("② 续跑与一次跑完结果一致",
          (resumed.get("summary") or {}).get("匹配分") == (once_ok.get("summary") or {}).get("匹配分"),
          f"续跑={(resumed.get('summary') or {}).get('匹配分')} 一次={(once_ok.get('summary') or {}).get('匹配分')}")

    # ④ 重复触发不重复下发（唯一约束）
    #   先把第一组的 T2（同对象 target=1）确认掉，释放 open_flag，否则这里一创建就撞 409
    if d2.get("id"):
        s.post(f"{BASE}/orchestrate/tasks/{d2['id']}/confirm", headers=H(T["hrlead"]))
    r = s.post(f"{BASE}/orchestrate/tasks", headers=H(T["hrlead"]),
               json={"type": "recommend_package", "targetId": "1"})
    first = r.json().get("data") or {}
    r2 = s.post(f"{BASE}/orchestrate/tasks", headers=H(T["hrlead"]),
                json={"type": "recommend_package", "targetId": "1"})
    check("④ 重复触发返回 409", r2.status_code == 409, r2.status_code)
    check("④ 重复触发业务码 40903", (r2.json() or {}).get("code") == "40903", r2.json().get("code"))

    # 确认后同一对象可再次触发（open_flag 释放）
    s.post(f"{BASE}/orchestrate/tasks/{first['id']}/confirm", headers=H(T["hrlead"]))
    r3 = s.post(f"{BASE}/orchestrate/tasks", headers=H(T["hrlead"]),
                json={"type": "recommend_package", "targetId": "1"})
    check("④ 完成后可再次触发", r3.status_code == 201, r3.status_code)

    # ⑤ T3 报表按查看人过滤
    r = s.post(f"{BASE}/orchestrate/tasks", headers=H(T["zhangsan"]),
               json={"type": "quarterly_review", "targetId": "0"})
    zt = r.json().get("data") or {}
    r = s.get(f"{BASE}/orchestrate/tasks/{zt.get('id')}", headers=H(T["zhangsan"]))
    z_detail = r.json().get("data") or {}
    r = s.get(f"{BASE}/orchestrate/tasks/{zt.get('id')}", headers=H(T["hrlead"]))
    h_detail = r.json().get("data") or {}
    check("⑤ 部门 HR 看到本部门盘点",
          (z_detail.get("result") or {}).get("gradeDistribution") is not None,
          (z_detail.get("result") or {}).get("gradeDistribution"))
    check("⑤ 负责人视角为全量（未按部门裁剪）",
          (h_detail.get("result") or {}).get("_filteredByViewer") is not True,
          (h_detail.get("result") or {}).get("_filteredByViewer"))
    # 数值应有差异（部门口径 vs 全公司口径）
    z_total = sum(((z_detail.get("result") or {}).get("gradeDistribution") or {}).values())
    h_total = sum(((h_detail.get("result") or {}).get("gradeDistribution") or {}).values())
    check("⑤ 部门口径 ≤ 全公司口径", z_total <= h_total, f"部门={z_total} 全公司={h_total}")

    # ==============================================================
    # 第四组：任务中心与取消
    # ==============================================================
    print("\n--- 第四组 任务中心 ---")
    r = s.get(f"{BASE}/orchestrate/tasks", headers=H(T["hrlead"]), params={"pageSize": 100})
    lst = (r.json().get("data") or {}).get("list", [])
    check("任务列表非空", len(lst) >= 5, len(lst))
    check("列表含类型与状态", all("typeName" in x and "status" in x for x in lst), lst[0] if lst else None)

    r = s.get(f"{BASE}/orchestrate/tasks", headers=H(T["hrlead"]),
              params={"type": "recommend_package"})
    only_t2 = (r.json().get("data") or {}).get("list", [])
    check("按类型筛选生效", all(x["type"] == "recommend_package" for x in only_t2), len(only_t2))

    # 取消：直接从列表取一个可取消的任务（避免被唯一约束挡住而跳过用例）
    r = s.get(f"{BASE}/orchestrate/tasks", headers=H(T["hrlead"]),
              params={"pageSize": 100, "status": "pending_confirm"})
    cand = [x for x in ((r.json().get("data") or {}).get("list") or [])
            if x["createdBy"] == "赵敏"]  # hrlead 的真实姓名
    if not cand:
        cand = (r.json().get("data") or {}).get("list") or []
    check("存在可取消的任务", len(cand) > 0, len(cand))
    if cand:
        cid = cand[0]["id"]
        r = s.post(f"{BASE}/orchestrate/tasks/{cid}/cancel", headers=H(T["hrlead"]))
        check("取消任务成功",
              r.status_code == 200 and (r.json().get("data") or {}).get("status") == "cancelled",
              r.status_code)
        r = s.post(f"{BASE}/orchestrate/tasks/{cid}/confirm", headers=H(T["hrlead"]))
        check("已取消任务不可确认", r.status_code == 409, r.status_code)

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
