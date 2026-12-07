"""
岗位管理页（方案 B）端到端回归

覆盖：
  1) 服务健康 / 登录 / 权限点
  2) GET /positions 的状态筛选、关键词搜索、分页字段
  3) 发布权限正反例（业务负责人 403；不存在的 id 避免真实数据变更）
  4) HR 负责人真实发布草稿 id=47 → 落库 → 出现在已发布列表（匹配页口径）
  5) vite 代理链路 /api/v1/positions 与 SPA 路由 /positions
  6) 前端接线静态检查（路由 / 菜单 / 页面 / API）

可重复运行：仅当 id=47 仍为 draft 时才执行发布动作，否则跳过写操作只做只读校验。
用法（backend 目录下）：python tests/position_manage_regression.py
"""
import sys
from pathlib import Path

import requests
from sqlalchemy import text

from app.db.session import SessionLocal

BASE = "http://127.0.0.1:8013/api/v1"
FRONT = "http://127.0.0.1:5173/api/v1"
PASS: list[str] = []
FAIL: list[str] = []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + ((" | " + str(detail)) if detail else ""))


def login(username):
    r = requests.post(
        f"{BASE}/auth/login", json={"username": username, "password": "demo1234"}, timeout=20
    )
    assert r.status_code == 200, (username, r.status_code, r.text)
    d = r.json()["data"]
    return d["access_token"], d["user"]


def H(token):
    return {"Authorization": "Bearer " + token}


hrlead, hr_user = login("hrlead")
wangqiang, wq_user = login("wangqiang")
zhangsan, zs_user = login("zhangsan")

# ---------- 1. 健康与权限点 ----------
h = requests.get("http://127.0.0.1:8013/health", timeout=10)
check("后端 /health 正常", h.status_code == 200 and h.json().get("status") == "ok", h.json())
check("hrlead = HR 负责人且有 position:publish", hr_user.get("role_code") == "hr_lead" and "position:publish" in hr_user.get("perms", []), hr_user.get("role_name"))
check("wangqiang 业务负责人无 position:publish", "position:publish" not in wq_user.get("perms", []), wq_user.get("role_name"))
check("zhangsan HR 专员无 position:write", "position:write" not in zs_user.get("perms", []), zs_user.get("role_name"))

# ---------- 2. 列表与筛选 ----------
allp = requests.get(f"{BASE}/positions", headers=H(hrlead), params={"page": 1, "pageSize": 20}, timeout=20).json()["data"]
draft = requests.get(f"{BASE}/positions", headers=H(hrlead), params={"status": "draft"}, timeout=20).json()["data"]
pub = requests.get(f"{BASE}/positions", headers=H(hrlead), params={"status": "published"}, timeout=20).json()["data"]
check("列表返回 total/list/page/pageSize", all(k in allp for k in ("total", "list", "page", "pageSize")), allp["total"])
check("草稿筛选结果全为 draft", all(p["status"] == "draft" for p in draft["list"]), draft["total"])
check("已发布筛选结果全为 published", all(p["status"] == "published" for p in pub["list"]), pub["total"])
check("列表字段含 matchedCount/weightVersion/publishedAt", all(k in allp["list"][0] for k in ("matchedCount", "weightVersion", "publishedAt")), list(allp["list"][0].keys()))
kw = requests.get(f"{BASE}/positions", headers=H(hrlead), params={"keyword": "AI开发"}, timeout=20).json()["data"]
check("关键词搜索命中 AI开发应用", any("AI开发" in p["name"] for p in kw["list"]), kw["total"])
ro = requests.get(f"{BASE}/positions", headers=H(zhangsan), params={"pageSize": 50}, timeout=20)
check("只读角色可正常访问岗位列表", ro.status_code == 200 and ro.json().get("code") == 0, ro.json().get("data", {}).get("total"))

# ---------- 3. 越权反例（不存在的 id，权限拦截先行，不改数据） ----------
r = requests.post(f"{BASE}/positions/99999999/publish", headers=H(wangqiang), timeout=20)
check("业务负责人发布返回 403", r.status_code == 403, r.status_code)

# ---------- 4. 前端代理与 SPA 路由 ----------
r = requests.get(f"{FRONT}/positions", headers=H(hrlead), params={"status": "draft"}, timeout=20)
check("vite 代理 /api/v1/positions 可用", r.status_code == 200 and r.json().get("code") == 0, r.status_code)
r = requests.get("http://127.0.0.1:5173/positions", timeout=20)
check("SPA 路由 /positions 返回页面", r.status_code == 200 and "<html" in r.text.lower(), r.status_code)

# ---------- 5. 真实发布（幂等） ----------
db = SessionLocal()
row = db.execute(text("SELECT id, status FROM position_model WHERE id=47 AND deleted_at IS NULL")).fetchone()
did_publish = bool(row and row[1] == "draft")
if did_publish:
    r = requests.post(f"{BASE}/positions/47/publish", headers=H(hrlead), timeout=30)
    check("HR 负责人发布草稿返回 200", r.status_code == 200, r.text[:120])
    check("返回 status=published", (r.json().get("data") or {}).get("status") == "published", r.json().get("data"))
else:
    check("发布动作（此前已发布，幂等跳过）", True, f"当前 status={row[1] if row else 'missing'}")

# 必须用新 Session 复验：上面的 Session 在发布前已开启 REPEATABLE READ 快照，
# 看不到后端服务随后提交的数据（首轮 3 项 FAIL 即由此产生，非功能缺陷）。
db.close()
db = SessionLocal()
after = db.execute(text("SELECT status, published_by, published_at, version FROM position_model WHERE id=47")).fetchone()
check("DB 落库 status=published", after and after[0] == "published", after)
check("DB 落库 published_by=1421（赵敏）", after and after[1] == 1421, after[1] if after else None)
check("DB 落库 published_at 非空", after and after[2] is not None)
pub2 = requests.get(f"{BASE}/positions", headers=H(hrlead), params={"status": "published", "keyword": "AI开发应用"}, timeout=20).json()["data"]
check("发布后出现在已发布列表（匹配页同口径）", any(p["id"] == "47" for p in pub2["list"]), pub2["total"])
draft2 = requests.get(f"{BASE}/positions", headers=H(hrlead), params={"status": "draft"}, timeout=20).json()["data"]
if did_publish:
    check("草稿数相应减少", draft2["total"] == draft["total"] - 1, f"{draft['total']} -> {draft2['total']}")
else:
    check("幂等复跑：草稿数保持不变", draft2["total"] == draft["total"], f"{draft['total']} -> {draft2['total']}")
db.close()

# ---------- 6. 前端接线静态检查 ----------
src = Path(__file__).resolve().parents[2] / "frontend" / "src"
router = (src / "router" / "index.ts").read_text(encoding="utf-8")
layout = (src / "views" / "layout" / "MainLayout.vue").read_text(encoding="utf-8")
page = (src / "views" / "position" / "list.vue").read_text(encoding="utf-8")
api = (src / "api" / "match.ts").read_text(encoding="utf-8")
check("路由注册 /positions → PositionList", "path: 'positions'" in router and "PositionList" in router)
check("侧栏注册岗位管理菜单", 'index="/positions"' in layout and "岗位管理" in layout)
check("页面按 position:publish 显隐发布按钮", "canPublish" in page and "hasPerm('position:publish')" in page)
check("API 定义 publishPosition 并指向发布接口", "export function publishPosition" in api and "/publish" in api)

print(f"\n汇总: {len(PASS)} PASS / {len(FAIL)} FAIL")
if FAIL:
    print("失败项:", FAIL)
sys.exit(1 if FAIL else 0)
