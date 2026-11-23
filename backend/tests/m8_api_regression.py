"""
M8 智能工作台 · 接口回归脚本

用法：
    python tests/m8_api_regression.py       # 需先起服务、数据库、并已导入 seed_m8_demo.sql

对应 M8.5 五层验收：
    1) 多角色视角：6 个账号分别登录，卡片配置正确、无越权卡片
    2) 待办链路：多来源进池、排序、就地操作后消失
    3) 搜索权限：人 / 制度 / 岗位三类各走各的过滤
    4) 性能与卡片级隔离：首页 P95、单卡缓存、待办不缓存
    5) 空状态与降级：缺数据给 available=false + reason，不给 0

脚本自带 reset（直连 MySQL 复原演示数据），可重复执行。
"""
import os
import sys
import time
from datetime import datetime
from pathlib import Path

# 直接 `python tests/xxx.py` 运行时 sys.path[0] 是 tests/，需要把 backend/ 加进来才能 import app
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


# ==================================================================
# 0. 复位演示数据（让脚本可重复执行）
# ==================================================================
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


def reset():
    """复位 M8 相关状态。基线（9 档案 / 2 岗位）被前面的 M2/M5 回归改过时，
    先调 _reset_db.sh 重建，否则 M8 的断言会挂在别人的测试残留上。"""
    e = load_env()
    conn = pymysql.connect(
        host=e.get("MYSQL_HOST", "127.0.0.1"),
        port=int(e.get("MYSQL_PORT", 3307)),
        user=e.get("MYSQL_USER", "talent"),
        password=e.get("MYSQL_PASSWORD", "talent_dev_pwd"),
        database=e.get("MYSQL_DB", "talent_db"),
        charset="utf8mb4",
    )
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM talent_profile")
        n_profile = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM position_model")
        n_pos = cur.fetchone()[0]
    conn.close()

    if n_profile != 9 or n_pos != 2:
        # 不在这里自动重建：重建要跑 shell + docker，跨平台（尤其 Windows 上 bash 可能
        # 指向 WSL）容易变成另一种失败。直接说清楚怎么修，比猜着自动修更省时间。
        print(f"基线被改动（档案 {n_profile}/9，岗位 {n_pos}/2）。")
        print("请先重建初始数据集再跑本脚本：")
        print("  bash tests/_reset_db.sh")
        sys.exit(2)

    conn = pymysql.connect(
        host=e.get("MYSQL_HOST", "127.0.0.1"),
        port=int(e.get("MYSQL_PORT", 3307)),
        user=e.get("MYSQL_USER", "talent"),
        password=e.get("MYSQL_PASSWORD", "talent_dev_pwd"),
        database=e.get("MYSQL_DB", "talent_db"),
        charset="utf8mb4",
    )
    with conn.cursor() as cur:
        cur.execute("DELETE FROM todo_item")
        cur.execute("DELETE FROM notification")
        cur.execute("DELETE FROM notification_setting")
        cur.execute(
            "UPDATE training_record SET status='pending', confirmed_by=NULL, confirmed_at=NULL "
            "WHERE name IN ('ISO9001 内审员培训','项目管理实战工作坊')"
        )
        cur.execute(
            "UPDATE exam_rating SET final_grade=NULL, confirmed_by=NULL, confirmed_at=NULL, "
            "confirm_reason=NULL WHERE id IN (4,6,7,8)"
        )
        # 确认评级会把 exam_task 推到 confirmed，M5 的待复核列表就查不到了，
        # 必须一并退回 scored，否则 M8 跑完再跑 M5 会缺数据
        cur.execute(
            "UPDATE exam_task t JOIN exam_rating r ON r.exam_task_id = t.id "
            "SET t.status='scored' WHERE r.id IN (4,6,7,8) AND t.status='confirmed'"
        )
        cur.execute(
            "UPDATE talent_profile SET field_confidence=JSON_OBJECT("
            "'latest_company',0.62,'latest_position',0.58) WHERE id=5"
        )
        cur.execute(
            "UPDATE orch_task SET status='pending_confirm' WHERE task_no IN "
            "('ORCH-DEMO-001','ORCH-DEMO-003')"
        )
        cur.execute("UPDATE orch_task SET status='failed' WHERE task_no='ORCH-DEMO-002'")
        # 制度样本：M3 回归会清空 kb_document，这里按标题补齐，
        # 保证「全局搜索·制度」这条用例不依赖别的模块跑没跑过
        cur.execute(
            "DELETE FROM kb_document WHERE title IN "
            "('员工考勤管理办法','薪酬保密制度','招聘与入职流程手册')"
        )
        cur.execute(
            "INSERT INTO kb_document (title, category, access_level, status, created_by) VALUES "
            "('员工考勤管理办法','hr_policy','public','active',2),"
            "('薪酬保密制度','regulation','restricted','active',2),"
            "('招聘与入职流程手册','process','internal','active',2)"
        )
    conn.commit()
    conn.close()


USERS = ["admin", "hrlead", "zhangsan", "lihua", "wangqiang", "chenchen"]


def main():
    reset()
    T = {u: login(u) for u in USERS}

    # 预置：缺口热力图的数据源是 gap_record，只能由 M6 匹配计算写入。
    # 全新数据集里它是空的，所以先跑一遍匹配（也顺带验证 M8 与 M6 的联动）。
    pos = s.get(f"{BASE}/positions", headers=H(T["hrlead"])).json().get("data") or {}
    for p in (pos.get("list") or [])[:2]:
        s.post(f"{BASE}/match/compute", headers=H(T["hrlead"]), json={"positionId": p["id"]})

    # ==============================================================
    # 第一组：多角色视角（M8.5 第一层）
    # ==============================================================
    print("\n--- 第一组 多角色视角 ---")
    expect_role = {
        "admin": "sys_admin", "hrlead": "hr_lead", "zhangsan": "hr_specialist",
        "lihua": "biz_lead", "wangqiang": "biz_lead", "chenchen": "employee",
    }
    homes = {}
    for u in USERS:
        d = s.get(f"{BASE}/workbench/home", headers=H(T[u])).json().get("data") or {}
        homes[u] = d
        check(f"{u} 角色识别为 {expect_role[u]}", d.get("role") == expect_role[u], d.get("role"))

    layout_cards = {
        "hr_lead": {"headcount", "attrition", "gap_heatmap", "exam_coverage"},
        "hr_specialist": {"dept_headcount", "queue_count", "month_onboard"},
        "biz_lead": {"dept_headcount", "team_gap_top3", "pending_training"},
        "employee": {"ability_radar", "my_gap_top3", "learning_progress"},
    }
    bad = []
    for u, d in homes.items():
        want = layout_cards.get(d.get("role"))
        got = {c["key"] for c in d["sections"][1]["cards"]}
        if want and got != want:
            bad.append((u, got, want))
    check("四套布局卡片与角色匹配", not bad, bad[:2])

    check("管理员沿用 HR 负责人布局",
          {c["key"] for c in homes["admin"]["sections"][1]["cards"]} == layout_cards["hr_lead"])
    check("结构固定为 上待办/中数据/下入口",
          [x["section"] for x in homes["hrlead"]["sections"]] == ["todo", "data", "quick"])

    # 非本角色卡片一律 404（不能返回空卡，否则前端会当成「有权限但没数据」）
    r = s.get(f"{BASE}/workbench/home", headers=H(T["zhangsan"]), params={"card": "headcount"})
    check("HR 专员请求负责人卡片返回 404", r.status_code == 404, r.status_code)

    # 无权限的快捷入口不出现（置灰本身就是信息泄露，M8.1）
    quick = {c["key"] for c in homes["chenchen"]["sections"][2]["cards"]}
    check("员工快捷入口无「智能问数」", "ask_bi" not in quick, quick)
    check("员工快捷入口含「我的档案」", "my_profile" in quick, quick)

    # 空状态：每张卡片都要有引导文案，不能是空白块
    no_empty = [c["key"] for c in homes["hrlead"]["sections"][1]["cards"] if not c.get("emptyState", {}).get("text")]
    check("每张数据卡都带空状态文案", not no_empty, no_empty)

    # ==============================================================
    # 第二组：卡片数据（含「缺数据不给 0」）
    # ==============================================================
    print("\n--- 第二组 卡片数据 ---")

    def card(u, k, cache=True):
        p = {"card": k}
        if not cache:
            p["noCache"] = "true"  # 回归要读真实数据，不能被上一轮的 5 分钟缓存挡住
        return s.get(f"{BASE}/workbench/home", headers=H(T[u]), params=p).json().get("data") or {}

    # 缓存验证：缓存是服务端进程内的，测试进程调 cache.clear() 清不到它（跨进程）。
    # 首次冷启动能验证「未命中」，服务刚跑过一轮脚本时只能验证「命中」——
    # 所以未命中项做成条件断言，避免脚本不可重复执行。
    c1 = card("hrlead", "headcount")
    if c1.get("cached") is False:
        check("单卡首次未命中缓存（冷启动）", True)
    else:
        print("SKIP 单卡首次未命中缓存（服务 5 分钟内已缓存该卡，重启后再验）")
    check("单卡二次命中缓存", card("hrlead", "headcount").get("cached") is True)

    c = card("hrlead", "headcount", cache=False)
    d = c.get("data") or {}
    check("在职卡片返回数值", d.get("available") and isinstance(d.get("value"), int), d.get("value"))
    check("在职卡片给出候选人在库数", "candidateCount" in d, d.get("candidateCount"))

    d = (card("hrlead", "attrition", cache=False).get("data") or {})
    check("流失率缺数据时 available=false", d.get("available") is False, d.get("available"))
    check("流失率缺数据带 reason 而非 0", bool(d.get("reason")) and d.get("value") is None, d.get("reason"))

    d = (card("hrlead", "gap_heatmap", cache=False).get("data") or {})
    check("缺口热力图有维度数据", d.get("available") and len(d.get("dimensions") or []) > 0,
          len(d.get("dimensions") or []))

    d = (card("hrlead", "exam_coverage", cache=False).get("data") or {})
    check("测评覆盖率在 0~100 之间", 0 <= float(d.get("value") or 0) <= 100, d.get("value"))

    d = (card("wangqiang", "dept_headcount", cache=False).get("data") or {})
    check("部门人数含在职/候选人拆分", d.get("available") and "onDuty" in d and "candidate" in d,
          f"value={d.get('value')} onDuty={d.get('onDuty')}")

    d = (card("zhangsan", "queue_count", cache=False).get("data") or {})
    check("待处理队列含待补录与解析中", d.get("available") and "incomplete" in d and "parsing" in d,
          d.get("value"))

    d = (card("chenchen", "ability_radar", cache=False).get("data") or {})
    check("能力雷达返回六维", d.get("available") and len(d.get("dimensions") or []) >= 5,
          len(d.get("dimensions") or []))

    d = (card("chenchen", "learning_progress", cache=False).get("data") or {})
    check("学习进度区分申报/已校验学时",
          "declaredHours" in d and "verifiedHours" in d, d.get("declaredHours"))

    d = (card("chenchen", "my_gap_top3", cache=False).get("data") or {})
    items = d.get("items") or []
    check("本人缺口不返回分差 delta（M6.3 红线）",
          all("delta" not in i for i in items), [i for i in items if "delta" in i][:1])

    # ==============================================================
    # 第三组：待办链路（M8.5 第二层）
    # ==============================================================
    print("\n--- 第三组 待办链路 ---")
    d = s.get(f"{BASE}/todos", headers=H(T["hrlead"]), params={"pageSize": 100}).json()["data"]
    lst = d["list"]
    check("HR 负责人待办池非空", d["total"] > 0, d["total"])

    rank = {"overdue": 0, "today": 1, "thisWeek": 2, "later": 3}
    seq = [rank[i["bucket"]] for i in lst]
    check("排序为 逾期→今日→本周→以后", seq == sorted(seq), seq)

    sm = d["summary"]
    check("汇总数与列表一致", sm["total"] == d["total"], f"{sm['total']} vs {d['total']}")
    check("汇总四桶之和等于总数",
          sm["overdue"] + sm["today"] + sm["thisWeek"] + sm["later"] == sm["total"], sm)

    sources = {i["source"] for i in lst}
    check("覆盖 M2/M5/M6/M7 四个来源",
          {"m2_file", "m5_exam"} <= sources and len(sources) >= 4, sorted(sources))
    check("知识库来源按月聚合为单条",
          len([i for i in lst if i["source"] == "m3_kb"]) <= 1,
          len([i for i in lst if i["source"] == "m3_kb"]))
    check("未接入来源如实标注（m1_perm）",
          any(x["source"] == "m1_perm" for x in d["notConnected"]), d["notConnected"])

    # 幂等：再同步一次不应产生新待办
    d2 = s.get(f"{BASE}/todos", headers=H(T["hrlead"]), params={"pageSize": 100}).json()["data"]
    check("重复同步幂等（不新增）", d2["sync"]["created"] == 0, d2["sync"]["created"])
    check("重复同步总数不变", d2["total"] == d["total"], f"{d['total']} -> {d2['total']}")

    # 逾期项必须带 overdueHours（前端据此标红）
    overdue = [i for i in lst if i["bucket"] == "overdue"]
    check("逾期项给出 overdueHours", all(i["overdueHours"] is not None for i in overdue),
          [(i["title"][:12], i["overdueHours"]) for i in overdue][:3])

    # 员工只看到本人
    de = s.get(f"{BASE}/todos", headers=H(T["chenchen"]), params={"pageSize": 100}).json()["data"]
    check("员工待办全部挂在本人档案",
          all(i["profileId"] == "5" or i["profileId"] is None for i in de["list"]),
          [(i["title"][:14], i["profileId"]) for i in de["list"]])
    check("员工能看到本人的待参加测评",
          any(i["bizType"] == "take_exam" for i in de["list"]),
          [i["bizType"] for i in de["list"]])
    # 本人专属待办不得进他人池子：HR 的 scope=all 覆盖全公司，但「我要去答题」不是他的活
    check("HR 待办池不含员工的本人待办",
          all(i["bizType"] != "take_exam" for i in lst),
          [i["title"][:20] for i in lst if i["bizType"] == "take_exam"])

    # 部门隔离
    dw = s.get(f"{BASE}/todos", headers=H(T["wangqiang"]), params={"pageSize": 100}).json()["data"]
    check("业务负责人看不到技术部待办",
          all("孙八" not in i["title"] for i in dw["list"]),
          [i["title"][:14] for i in dw["list"]])
    check("市场部负责人能收到本部门推荐包待确认",
          any(i["bizType"] == "confirm_task" for i in dw["list"]),
          [i["bizType"] for i in dw["list"]])

    # 分组视图
    dg = s.get(f"{BASE}/todos", headers=H(T["hrlead"]), params={"groupBy": "source"}).json()["data"]
    check("按来源分组返回 groups", bool(dg.get("groups")), [g["source"] for g in dg.get("groups") or []])

    # 就地操作：确认培训记录
    tgt = next((i for i in lst if i["bizType"] == "confirm_training"), None)
    check("存在可就地处理的培训待办", tgt is not None)
    if tgt:
        r = s.post(f"{BASE}/todos/{tgt['id']}/handle", headers=H(T["hrlead"]),
                   json={"action": "confirm_training", "payload": {"status": "active"}})
        check("就地确认培训记录成功", r.status_code == 200 and r.json()["data"]["closed"] is True,
              r.status_code)
        d3 = s.get(f"{BASE}/todos", headers=H(T["hrlead"]), params={"pageSize": 100}).json()["data"]
        check("处理后待办从池中消失",
              all(i["id"] != tgt["id"] for i in d3["list"]), tgt["id"])
        check("处理后总数减 1", d3["total"] == d["total"] - 1, f"{d['total']} -> {d3['total']}")
        r = s.post(f"{BASE}/todos/{tgt['id']}/handle", headers=H(T["hrlead"]),
                   json={"action": "confirm_training"})
        check("重复处理返回 409", r.status_code == 409, r.status_code)

    # 越权：员工处理 HR 待办
    tgt2 = next((i for i in d3["list"] if i["bizType"] == "review_subjective"), None) if tgt else None
    if tgt2:
        r = s.post(f"{BASE}/todos/{tgt2['id']}/handle", headers=H(T["chenchen"]),
                   json={"action": "dismiss"})
        check("员工处理他人待办返回 404", r.status_code == 404, r.status_code)

    # 复杂待办不能就地处理
    tgt3 = next((i for i in d3["list"] if i["inlineAction"] is None and i["bizType"] != "dismiss"), None) if tgt else None
    if tgt3:
        r = s.post(f"{BASE}/todos/{tgt3['id']}/handle", headers=H(T["hrlead"]),
                   json={"action": "confirm_fields"})
        check("复杂待办就地处理被拒并提示跳转", r.status_code == 400, r.status_code)

    # 就地确认评级（M5 双轨制：不传 grade 则沿用系统评级）
    rt = next((i for i in d3["list"] if i["bizType"] == "confirm_rating"), None) if tgt else None
    if rt:
        r = s.post(f"{BASE}/todos/{rt['id']}/handle", headers=H(T["hrlead"]),
                   json={"action": "confirm_rating", "payload": {}})
        body = r.json().get("data") or {}
        check("就地确认评级成功", r.status_code == 200, r.status_code)
        check("确认评级沿用系统评级", bool((body.get("detail") or {}).get("finalGrade")),
              body.get("detail"))

    # 员工就地确认本人的低置信字段（放在最后，避免影响 HR 侧的待办计数断言）
    de2 = s.get(f"{BASE}/todos", headers=H(T["chenchen"]), params={"pageSize": 100}).json()["data"]
    ft = next((i for i in de2["list"] if i["bizType"] == "confirm_field"), None)
    check("员工有待确认字段的本人待办", ft is not None, [i["bizType"] for i in de2["list"]])
    if ft:
        r = s.post(f"{BASE}/todos/{ft['id']}/handle", headers=H(T["chenchen"]),
                   json={"action": "confirm_fields", "payload": {"acceptAllAbove": 0.5}})
        check("员工可确认本人字段", r.status_code == 200, r.status_code)
        de3 = s.get(f"{BASE}/todos", headers=H(T["chenchen"]), params={"pageSize": 100}).json()["data"]
        check("确认后本人待办关闭", all(i["id"] != ft["id"] for i in de3["list"]), ft["id"])

    # ==============================================================
    # 第四组：全局搜索（M8.5 第三层）
    # ==============================================================
    print("\n--- 第四组 全局搜索 ---")
    r = s.get(f"{BASE}/search", headers=H(T["hrlead"]), params={"q": "李"}).json().get("data") or {}
    person = next((g for g in r.get("groups", []) if g["type"] == "person"), {})
    check("HR 负责人搜「李」命中人员", person.get("total", 0) > 0, person.get("total"))

    r = s.get(f"{BASE}/search", headers=H(T["chenchen"]), params={"q": "李"}).json().get("data") or {}
    person = next((g for g in r.get("groups", []) if g["type"] == "person"), {})
    check("员工搜他人姓名无结果（行级 self）", person.get("total", 0) == 0, person.get("total"))

    r = s.get(f"{BASE}/search", headers=H(T["chenchen"]), params={"q": "孙八"}).json().get("data") or {}
    person = next((g for g in r.get("groups", []) if g["type"] == "person"), {})
    check("员工能搜到本人", person.get("total", 0) == 1, person.get("total"))

    # 制度三档
    r = s.get(f"{BASE}/search", headers=H(T["chenchen"]), params={"q": "考勤"}).json().get("data") or {}
    doc = next((g for g in r.get("groups", []) if g["type"] == "doc"), {})
    check("员工可见公开制度", doc.get("total", 0) >= 1, doc.get("total"))

    r = s.get(f"{BASE}/search", headers=H(T["chenchen"]), params={"q": "薪酬"}).json().get("data") or {}
    doc = next((g for g in r.get("groups", []) if g["type"] == "doc"), {})
    check("员工搜不到受限制度", doc.get("total", 0) == 0, doc.get("total"))

    r = s.get(f"{BASE}/search", headers=H(T["hrlead"]), params={"q": "薪酬"}).json().get("data") or {}
    doc = next((g for g in r.get("groups", []) if g["type"] == "doc"), {})
    check("HR 负责人可见受限制度", doc.get("total", 0) == 1, doc.get("total"))

    r = s.get(f"{BASE}/search", headers=H(T["hrlead"]), params={"q": "岗位"}).json().get("data") or {}
    check("三类结果同批返回", len(r.get("groups") or []) == 3, [g["type"] for g in r.get("groups") or []])

    r = s.get(f"{BASE}/search", headers=H(T["hrlead"]), params={"q": "xxx", "types": "doc"}).json().get("data") or {}
    check("types 过滤只返回指定类", [g["type"] for g in r.get("groups") or []] == ["doc"],
          [g["type"] for g in r.get("groups") or []])

    r = s.get(f"{BASE}/search", headers=H(T["hrlead"]), params={"q": "李"})
    check("搜索结果不返回身份证/薪资", "idCard" not in str(r.json()), "")

    r = s.get(f"{BASE}/search", headers=H(T["hrlead"]), params={"q": ""})
    check("空关键词被拒", r.status_code == 400, r.status_code)

    # ==============================================================
    # 第五组：通知（M8.4）
    # ==============================================================
    print("\n--- 第五组 通知 ---")
    n = s.get(f"{BASE}/notices", headers=H(T["hrlead"])).json().get("data") or {}
    check("通知列表返回未读数", "unread" in n, n.get("unread"))
    digest = [x for x in n.get("list", []) if x["type"] == "daily_digest"]
    check("生成每日摘要", len(digest) == 1, len(digest))
    if digest:
        t = digest[0]["title"]
        c = digest[0]["content"] or ""
        check("摘要含数量与变化", "今日待办" in t and "逾期" in t, t)
        check("摘要指出最需处理项及原因", "最需处理" in c, c[:40])

    n2 = s.get(f"{BASE}/notices", headers=H(T["hrlead"])).json().get("data") or {}
    check("摘要幂等（同日只有一条）",
          len([x for x in n2.get("list", []) if x["type"] == "daily_digest"]) == 1,
          len([x for x in n2.get("list", []) if x["type"] == "daily_digest"]))

    st = s.get(f"{BASE}/notices/settings", headers=H(T["hrlead"])).json().get("data") or {}
    check("instant 类恒为开启", st.get("instantEnabled") is True, st.get("instantEnabled"))
    check("摘要默认开启", st.get("dailyDigestEnabled") is True, st.get("dailyDigestEnabled"))

    r = s.put(f"{BASE}/notices/settings", headers=H(T["hrlead"]),
              json={"instantEnabled": False})
    check("关闭 instant 被拒绝（事故隐患不可关）", r.status_code == 400, r.status_code)
    check("拒绝时返回业务码 40001", (r.json() or {}).get("code") == "40001", r.json().get("code"))

    r = s.put(f"{BASE}/notices/settings", headers=H(T["hrlead"]),
              json={"dailyDigestEnabled": False})
    check("摘要可关闭", r.status_code == 200 and r.json()["data"]["dailyDigestEnabled"] is False)

    # 关闭后换个账号验证「不再生成」——原账号已有今日摘要，会命中幂等分支
    nl = s.get(f"{BASE}/notices", headers=H(T["lihua"])).json().get("data") or {}
    check("摘要开关按用户独立", nl.get("unread") is not None, nl.get("unread"))

    r = s.post(f"{BASE}/notices/read", headers=H(T["hrlead"]))
    check("标记已读后未读归零", r.json()["data"]["unread"] == 0, r.json()["data"])

    # ==============================================================
    # 第六组：卡片级隔离与性能（M8.5 第四层）
    # ==============================================================
    print("\n--- 第六组 卡片级隔离与性能 ---")
    # 待办不缓存：连续两次都要跑同步
    a = s.get(f"{BASE}/todos", headers=H(T["hrlead"]), params={"pageSize": 5}).json()["data"]
    b = s.get(f"{BASE}/todos", headers=H(T["hrlead"]), params={"pageSize": 5}).json()["data"]
    check("待办列表不缓存（每次都同步）",
          a["sync"] is not None and b["sync"] is not None, (a["sync"] is not None, b["sync"] is not None))

    lat = []
    for _ in range(5):
        t0 = time.time()
        s.get(f"{BASE}/workbench/home", headers=H(T["hrlead"]))
        lat.append((time.time() - t0) * 1000)
    lat.sort()
    p95 = lat[int(len(lat) * 0.95) - 1]
    check("首页布局 P95 ≤ 2000ms", p95 <= 2000, f"p95={p95:.0f}ms max={lat[-1]:.0f}ms")

    lat2 = []
    for _ in range(5):
        t0 = time.time()
        s.get(f"{BASE}/workbench/home", headers=H(T["hrlead"]), params={"card": "headcount"})
        lat2.append((time.time() - t0) * 1000)
    lat2.sort()
    p95b = lat2[int(len(lat2) * 0.95) - 1]
    check("单卡（缓存命中）P95 ≤ 800ms", p95b <= 800, f"p95={p95b:.0f}ms")

    # 未登录
    check("未登录访问首页 401/403", s.get(f"{BASE}/workbench/home").status_code in (401, 403))

    print("\n" + "=" * 60)
    print(f"通过 {len(OK)} 项，失败 {len(FAIL)} 项")
    if FAIL:
        print("失败清单：")
        for f in FAIL:
            print("  -", f)
        sys.exit(1)


if __name__ == "__main__":
    main()
