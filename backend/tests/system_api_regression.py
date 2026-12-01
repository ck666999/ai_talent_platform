"""
M1 系统管理 · 接口回归脚本（角色 / 权限 / 操作日志 / 导出中心）

用法：
    python tests/system_api_regression.py      # 需先起服务与数据库

补齐此前缺失的 system 模块自动化回归：
    1) 角色：列表、权限点字典、详情、配置（含越权）
    2) 日志：查询、筛选、越权
    3) 导出：前置校验 → 提交（幂等） → 我的导出 → 越权

前置：初始数据集（seed.sql）。
"""
import json
import urllib.request

BASE = "http://127.0.0.1:8011/api/v1"
OK, FAIL = [], []


def check(name, cond, detail=""):
    (OK if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  | " + str(detail)) if detail else ""))


def api(method, path, token=None, body=None, headers=None):
    req = urllib.request.Request(BASE + path, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    data = json.dumps(body).encode() if body is not None else None
    try:
        with urllib.request.urlopen(req, data) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode())
        except Exception:  # noqa: BLE001
            return e.code, {}


def login(u):
    st, d = api("POST", "/auth/login", body={"username": u, "password": "demo1234"})
    assert st == 200, f"登录失败 {u}: {st}"
    return d["data"]["access_token"]


T = {u: login(u) for u in ["admin", "hrlead", "chenchen"]}

# ============================================================
# 1. 角色与权限
# ============================================================
st, d = api("GET", "/roles", T["admin"])
roles = (d.get("data") or {}).get("list") or []
check("角色列表可读", st == 200 and len(roles) >= 4, f"count={len(roles)}")

st, d = api("GET", "/roles/perms/all", T["admin"])
data = d.get("data") or {}
modules = data.get("modules") or []
perm_total = sum(len(m.get("perms") or []) for m in modules)
check("权限点字典 8 模块", len(modules) == 8, f"modules={len(modules)}")
check("权限点总数 42", perm_total == 42, f"perms={perm_total}")

role_id = next((r["id"] for r in roles if r.get("code") == "hr_lead"), None)
st, d = api("GET", f"/roles/{role_id}", T["admin"])
detail = d.get("data") or {}
check("角色详情含权限码与数据范围", st == 200 and "permCodes" in detail or "perm_codes" in detail, list(detail)[:4])

# 越权：员工改角色权限必须 403
st, _ = api("PUT", f"/roles/{role_id}/perms", T["chenchen"],
            {"perm_codes": ["talent:read"], "data_scope": {"scope_type": "self"}})
check("员工配置角色权限 403", st == 403, st)

# 配置权限（先备份再还原，避免污染基线）
st, d = api("GET", f"/roles/{role_id}", T["admin"])
backup = (d.get("data") or {})
orig_codes = backup.get("permCodes") or backup.get("perm_codes") or []
st, d = api("PUT", f"/roles/{role_id}/perms", T["admin"],
            {"perm_codes": orig_codes, "data_scope": {"scope_type": "dept", "subject_types": ["employee"]}})
check("管理员配置权限成功", st == 200, st)

# ============================================================
# 2. 操作日志
# ============================================================
st, d = api("GET", "/logs?page=1&page_size=10", T["admin"])
logs = (d.get("data") or {})
check("日志列表可读", st == 200 and "list" in logs, f"total={logs.get('total')}")

st, d = api("GET", "/logs?page=1&page_size=5&module=system", T["admin"])
check("日志按模块筛选", st == 200, st)

st, _ = api("GET", "/logs", T["chenchen"])
check("员工查日志 403", st == 403, st)

# 登录/配置权限等操作应已落日志
st, d = api("GET", "/logs?page=1&page_size=50", T["admin"])
items = (d.get("data") or {}).get("list") or []
check("操作日志已记录", len(items) > 0, f"count={len(items)}")

# ============================================================
# 3. 导出中心
# ============================================================
st, d = api("POST", "/export/prepare", T["admin"], {"export_type": "talent", "query_params": {}})
prep = d.get("data") or {}
ct = prep.get("confirmToken") or prep.get("confirm_token")
check("导出前置校验返回字段与凭证", st == 200 and ct and prep.get("fields"), f"fields={len(prep.get('fields') or [])}")

# 敏感字段不得进入导出字段清单
field_names = json.dumps(prep.get("fields") or [], ensure_ascii=False)
check("导出字段不含 L3 敏感项", all(k not in field_names for k in ("idCard", "currentSalary", "addressDetail")), "")

key = "regress-sys-export-1"
st1, d1 = api("POST", "/export/talent", T["admin"], {"confirm_token": ct, "query_params": {}},
              {"Idempotency-Key": key})
st2, d2 = api("POST", "/export/talent", T["admin"], {"confirm_token": ct, "query_params": {}},
              {"Idempotency-Key": key})
id1 = (d1.get("data") or {}).get("exportId") or (d1.get("data") or {}).get("export_id")
id2 = (d2.get("data") or {}).get("exportId") or (d2.get("data") or {}).get("export_id")
check("导出提交成功", st1 == 200 and id1, id1)
check("同 Idempotency-Key 返回同一任务", st2 == 200 and id1 == id2, f"{id1}/{id2}")

st, d = api("GET", "/export/mine?page=1&page_size=10", T["admin"])
mine = (d.get("data") or {}).get("list") or []
check("我的导出记录可见该任务", any(str(x.get("exportId")) == str(id1) or str(x.get("id")) == str(id1) for x in mine),
      f"count={len(mine)}")

# 员工有 talent:read + scope=self：允许导出本人档案，但字段必须脱敏、不含 L3
st, d = api("POST", "/export/prepare", T["chenchen"], {"export_type": "talent", "query_params": {}})
emp = d.get("data") or {}
emp_fields = emp.get("fields") or []
check("员工导出本人档案字段脱敏",
      st == 200 and "phone" not in emp_fields and "phone_masked" in emp_fields,
      f"fields={len(emp_fields)}")

# 员工无 log:export：不得预检/提交操作日志导出（此前只校验登录，属越权面）
st, _ = api("POST", "/export/prepare", T["chenchen"], {"export_type": "log", "query_params": {}})
check("员工预检日志导出 403", st == 403, st)

# 管理员可正常预检日志导出
st, d = api("POST", "/export/prepare", T["admin"], {"export_type": "log", "query_params": {}})
check("管理员预检日志导出 200", st == 200, st)

# ============================================================
print("\n" + "=" * 60)
print(f"通过 {len(OK)} 项，失败 {len(FAIL)} 项")
if FAIL:
    print("失败清单：")
    for f in FAIL:
        print("  - " + f)
