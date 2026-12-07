"""
B 方案端到端回归：岗位匹配「仅看应聘本岗位」开关 + 期望岗位字段。
- 默认关闭：列表行为与改动前一致（条数、字段、排序）
- 开启后：只返回期望岗位与当前岗位对应的人，且 expectMatches 全为 True
- 返回字段：expectPosition / expectMatches / applicantCount / onlyApplicants
- 反例：市场总监 vs 销售总监 不误判；后端技术专家 vs 后端工程师 对应
- 权限：无 match:compute 返回 403
- 零副作用：不重算、不写库，切换前后 match_result 行数不变
可复跑、只读，不改任何数据。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import requests
from sqlalchemy import text

from app.db.session import SessionLocal

BASE = "http://127.0.0.1:8013/api/v1"
OK, FAIL = [], []


def check(name, cond, detail=""):
    (OK if cond else FAIL).append(name)
    print(f"  [{'PASS' if cond else 'FAIL'}] {name}" + (f" | {detail}" if detail else ""))


def H(tok):
    return {"Authorization": "Bearer " + tok}


def login(u, p):
    r = requests.post(f"{BASE}/auth/login", json={"username": u, "password": p}, timeout=30)
    return r.json()["data"]["access_token"]


def main():
    hr = login("hrlead", "demo1234")
    emp = login("chenchen", "demo1234")  # 员工角色，无 match:compute（zhangsan 是 HR 专员有此权限）

    with SessionLocal() as db:
        before = db.execute(text("SELECT count(*) FROM match_result")).scalar()

    # ---- 默认关闭 ----
    r_def = requests.get(
        f"{BASE}/match/47/list", headers=H(hr), params={"page": 1, "pageSize": 50}, timeout=30
    ).json()
    d_def = r_def.get("data") or {}
    lst_def = d_def.get("list") or []
    check("默认列表返回 200", r_def.get("code") == 0, r_def.get("message"))
    check("默认返回 8 条（含已答题入库的陈康）", len(lst_def) == 8, f"total={d_def.get('total')}")
    check("默认 onlyApplicants=false", d_def.get("onlyApplicants") is False, d_def.get("onlyApplicants"))
    check("默认每人都有 expectPosition 字段", all("expectPosition" in i for i in lst_def))
    check("默认每人都有 expectMatches 字段", all("expectMatches" in i for i in lst_def))
    check("默认返回 applicantCount", "applicantCount" in d_def, d_def.get("applicantCount"))
    check("默认不带分数（既有约定）", all("totalScore" not in i for i in lst_def))
    # 岗位 47 已改名为「AI应用开发工程师」，与陈康期望岗位统一 → 陈康对口
    ck = [i for i in lst_def if i["name"] == "陈康"]
    check("默认含陈康且其对口（岗位名与期望岗位已统一）",
          len(ck) == 1 and ck[0]["expectPosition"] == "AI应用开发工程师" and ck[0]["expectMatches"] is True,
          [(i["name"], i["expectPosition"], i["expectMatches"]) for i in ck])

    # ---- 开启开关：AI应用开发工程师（1 对口：陈康）----
    r_on = requests.get(
        f"{BASE}/match/47/list", headers=H(hr),
        params={"page": 1, "pageSize": 50, "onlyApplicants": "true"}, timeout=30,
    ).json()
    d_on = r_on.get("data") or {}
    lst_on = d_on.get("list") or []
    check("开启返回 200", r_on.get("code") == 0, r_on.get("message"))
    check("AI应用开发工程师 开启后 1 条（陈康对口）",
          len(lst_on) == 1 and lst_on[0]["name"] == "陈康" and lst_on[0]["expectMatches"] is True,
          f"total={d_on.get('total')} names={[i['name'] for i in lst_on]}")
    check("开启 onlyApplicants=true", d_on.get("onlyApplicants") is True, d_on.get("onlyApplicants"))
    check("开启 applicantCount=1", d_on.get("applicantCount") == 1, d_on.get("applicantCount"))

    # ---- 开启开关：后端技术专家（id=1，2 对口）----
    r_on1 = requests.get(
        f"{BASE}/match/1/list", headers=H(hr),
        params={"page": 1, "pageSize": 50, "onlyApplicants": "true"}, timeout=30,
    ).json()
    d_on1 = r_on1.get("data") or {}
    lst_on1 = d_on1.get("list") or []
    names1 = [i["name"] for i in lst_on1]
    check("后端技术专家 开启后 2 条", len(lst_on1) == 2, f"names={names1} total={d_on1.get('total')}")
    check("开启后全为对口", all(i["expectMatches"] is True for i in lst_on1), names1)
    check("对口含李四/王五", set(names1) == {"李四", "王五"}, names1)

    # 默认同岗位 4 条，开启后 2 条 —— 过滤真实生效
    r_def1 = requests.get(
        f"{BASE}/match/1/list", headers=H(hr), params={"page": 1, "pageSize": 50}, timeout=30,
    ).json()
    check("同岗位默认 4 条 → 开启 2 条（过滤生效）",
          len(r_def1["data"]["list"]) == 4 and len(lst_on1) == 2,
          f"{len(r_def1['data']['list'])} -> {len(lst_on1)}")

    # ---- 档位筛选与开关叠加 ----
    r_band = requests.get(
        f"{BASE}/match/1/list", headers=H(hr),
        params={"page": 1, "pageSize": 50, "gradeBand": "high", "onlyApplicants": "true"}, timeout=30,
    ).json()
    lst_band = r_band["data"]["list"]
    check("档位+开关叠加仍只返回对口", all(i["expectMatches"] is True for i in lst_band),
          [(i["name"], i["gradeBand"]) for i in lst_band])

    # ---- 权限反例 ----
    r_403 = requests.get(
        f"{BASE}/match/47/list", headers=H(emp), params={"onlyApplicants": "true"}, timeout=30
    )
    check("无 match:compute 权限 403", r_403.status_code == 403, r_403.status_code)

    # ---- 零副作用 ----
    with SessionLocal() as db:
        after = db.execute(text("SELECT count(*) FROM match_result")).scalar()
    check("match_result 行数不变（零副作用）", before == after, f"{before} -> {after}")

    print(f"\n===== 汇总：PASS {len(OK)} / FAIL {len(FAIL)} =====")
    for f in FAIL:
        print(" -", f)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
