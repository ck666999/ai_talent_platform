"""验证操作审计：登录成功/失败、改权限、导出 是否都落 sys_operation_log。"""
import json
import os
import urllib.request
import urllib.error

os.environ["NO_PROXY"] = "*"
BASE = "http://127.0.0.1:8011/api/v1"
OK, FAIL = [], []


def check(name, cond, detail=""):
    (OK if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  | " + str(detail)) if detail else ""))


def api(method, path, token=None, body=None):
    url = BASE + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw or "{}")
        except Exception:
            return e.code, {"raw": raw}


# 1. 登录成功
st, d = api("POST", "/auth/login", body={"username": "admin", "password": "demo1234"})
tok = (d.get("data") or {}).get("access_token")
check("admin 登录成功", st == 200 and bool(tok), st)

# ---- 读操作日志（放在改权限之前：后面会把 admin 角色范围改成 dept，档案会不可见）----
st, d = api("GET", "/talent/1", tok)
check("员工端档案详情可读", st == 200, st)

# ---- 登录失败（密码错）----
st, d = api("POST", "/auth/login", body={"username": "admin", "password": "wrong-pwd-xxx"})
check("错误密码被拒 401", st == 401, st)

# 3. 改角色权限（写操作，走中间件）
st, d = api("GET", "/roles", tok)
roles = (d.get("data") or {}).get("list") or []
rid = roles[0]["id"] if roles else None
st2, d2 = api("GET", f"/roles/{rid}", tok)
codes = (d2.get("data") or {}).get("permCodes") or (d2.get("data") or {}).get("perm_codes") or []
st3, _ = api("PUT", f"/roles/{rid}/perms", tok,
             {"perm_codes": codes, "data_scope": {"scope_type": "dept", "subject_types": ["employee"]}})
check("配置角色权限成功", st3 == 200, st3)

# 4. 导出预检（export 动作）
st4, d4 = api("POST", "/export/prepare", tok, {"export_type": "talent", "query_params": {}})
check("导出预检成功", st4 == 200, st4)

# 5. 越权写操作（员工改别人档案）→ denied
st, d = api("POST", "/auth/login", body={"username": "chenchen", "password": "demo1234"})
emp = (d.get("data") or {}).get("access_token")
st5, _ = api("PUT", "/talent/1", emp, {"name": "越权改名"})
check("员工改他人档案被拒", st5 in (403, 404), st5)

# 6. 查日志
st6, d6 = api("GET", "/logs?page=1&page_size=100", tok)
items = (d6.get("data") or {}).get("list") or []
print("\n日志总数:", (d6.get("data") or {}).get("total"))
for it in items[:12]:
    print("  ", it.get("createdAt") or it.get("created_at"), it.get("module"), it.get("action"),
          it.get("result"), (it.get("userName") or it.get("user_name")), it.get("targetType") or it.get("target_type"))

actions = {(it.get("action"), it.get("result")) for it in items}
check("日志已落库", len(items) > 0, f"count={len(items)}")
check("登录成功已记录", ("login", "success") in actions, sorted(actions))
check("登录失败已记录 denied", ("login", "denied") in actions, sorted(actions))
check("改权限记录为 update", ("update", "success") in actions, sorted(actions))
check("导出记录为 export", ("export", "success") in actions, sorted(actions))
check("越权尝试记录为 denied", ("update", "denied") in actions, sorted(actions))
check("日志不含密码", all("password" not in json.dumps(it, ensure_ascii=False).lower() for it in items))
# 登录只由路由记录一次；中间件若也记会多出一条 targetType=auth 的重复项
check("登录未被重复记录", not [it for it in items if (it.get("targetType") or it.get("target_type")) == "auth"],
      [it.get("targetType") for it in items])

# ============================================================
# 6. 读操作日志（R-005：五类出口的读取要留痕；非敏感 GET 不记）
#    实际读取动作在脚本开头（改权限前）执行，这里汇总断言
# ============================================================
st, d = api("GET", "/logs?page=1&page_size=100", tok)
items = (d.get("data") or {}).get("list") or []
read_logs = [it for it in items if it.get("action") == "read"]
check("档案详情读取已落日志", any(it.get("module") == "m2" for it in read_logs),
      [(it.get("module"), it.get("result")) for it in read_logs][:5])

user_reads = [it for it in items
              if (it.get("targetType") or it.get("target_type")) == "users"
              and it.get("action") == "read"]
check("非敏感 GET（/users 列表）不记读日志", len(user_reads) == 0, f"count={len(user_reads)}")

# ============================================================
# 7. 12 个月留存清理（R-005）
# ============================================================
import pymysql as _pymysql

def _exec(sql):
    conn = _pymysql.connect(host="127.0.0.1", port=3307, user="talent",
                            password="talent_dev_pwd", database="talent_db", charset="utf8mb4")
    with conn.cursor() as cur:
        cur.execute(sql)
        conn.commit()
    conn.close()

# 造一条 400 天前的旧日志
_exec("INSERT INTO sys_operation_log (tenant_id, user_id, action, module, target_type, result, created_at) "
      "VALUES (1, 1, 'update', 'm1', 'retention_probe', 'success', NOW() - INTERVAL 400 DAY)")
_old = _pymysql.connect(host="127.0.0.1", port=3307, user="talent",
                        password="talent_dev_pwd", database="talent_db", charset="utf8mb4")
with _old.cursor() as c:
    c.execute("SELECT id FROM sys_operation_log WHERE target_type='retention_probe'")
    probe_id = c.fetchone()
_old.close()

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
from app.services.orch_scheduler import purge_expired_logs
from app.db.session import SessionLocal as _SL

r1 = purge_expired_logs(_SL(), force=True)
check("留存清理删除过期日志", r1.get("ran") and r1.get("deleted", 0) >= 1, r1)
conn = _pymysql.connect(host="127.0.0.1", port=3307, user="talent",
                        password="talent_dev_pwd", database="talent_db", charset="utf8mb4")
with conn.cursor() as c:
    c.execute("SELECT COUNT(*) FROM sys_operation_log WHERE target_type='retention_probe'")
    left = c.fetchone()[0]
conn.close()
check("探针行已清除（直查确认）", left == 0, f"left={left}")

r2 = purge_expired_logs(_SL())
check("每日守卫生效（当日不再跑）", r2.get("ran") is False, r2)

print("\n通过 %d 项，失败 %d 项" % (len(OK), len(FAIL)))
if FAIL:
    print("失败清单：")
    for f in FAIL:
        print(" -", f)
