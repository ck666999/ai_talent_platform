"""
验证标准（任务① 候选人邀请创建/重发接口）：
1) HR 创建邀请返回 token/链接，7 天有效期落库，库里只有 SHA256 不存明文
2) 重发使旧 token 立即失效（一次性）
3) 员工角色调用 403；邀请对象非候选人 400；行级不可见 404；非法 purpose 400
4) /h5/token 换取链路照常可用（新 token 可换、用后即失效）
5) 审计留痕
"""
import hashlib
import json
import os
import urllib.request
import urllib.error
from datetime import datetime

os.environ["NO_PROXY"] = "*"
import pymysql
from sms_test_helper import issue_dev_code

BASE = "http://127.0.0.1:8013/api/v1"
OK, FAIL = [], []


def check(name, cond, detail=""):
    (OK if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  | " + str(detail)) if detail else ""))


def api(method, path, token=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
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


def login(u):
    st, d = api("POST", "/auth/login", body={"username": u, "password": "demo1234"})
    return (d.get("data") or {}).get("access_token")


def db_query(sql):
    conn = pymysql.connect(host="127.0.0.1", port=3306, user="root",
                           password="123456", database="talent_db", charset="utf8mb4")
    with conn.cursor() as cur:
        cur.execute(sql)
        rows = cur.fetchall()
    conn.close()
    return rows


T = {u: login(u) for u in ("admin", "hrlead", "zhangsan", "chenchen")}
ADMIN = T["admin"]
check("四个账号登录成功", all(T.values()), [u for u, t in T.items() if not t])

# ---- 1. HR 创建邀请（候选人档案，从库中取一个有手机号的候选人）----
rows = db_query("SELECT id,name,phone FROM talent_profile WHERE subject_type='candidate' "
                "AND deleted_at IS NULL AND phone<>'' ORDER BY id LIMIT 1")
cid, cname, cphone = rows[0]
st, d = api("POST", f"/talent/{cid}/invite", T["hrlead"], {"purpose": "upload_resume"})
inv = d.get("data") or {}
check("① 创建邀请成功", st == 200 and inv.get("inviteToken"), f"{st} {inv.get('inviteId')}")
check("① 返回链接含明文 token", inv.get("inviteToken") in (inv.get("inviteUrl") or ""), inv.get("inviteUrl"))
check("① 有效期≈7天",
      inv.get("expiresAt") and 6.9 <= (datetime.fromisoformat(inv["expiresAt"]) - datetime.now()).total_seconds() / 86400 <= 7.1,
      inv.get("expiresAt"))
check("① 手机号与档案一致", inv.get("phone") == cphone, f"{inv.get('phone')} vs {cphone}")

h = hashlib.sha256(inv["inviteToken"].encode()).hexdigest()
rows = db_query(f"SELECT token_hash, purpose, created_by FROM candidate_invite WHERE id={inv['inviteId']}")
check("① 库中存 SHA256 且不存明文", rows and rows[0][0] == h and inv["inviteToken"].encode() not in str(rows).encode(), rows)
check("① purpose 落库正确", rows and rows[0][1] == "upload_resume", rows[0] if rows else None)
check("① created_by=操作人", rows and str(rows[0][2]) != "None", rows[0] if rows else None)

# ---- 2. 重发使旧 token 立即失效 ----
st, d = api("POST", f"/talent/{cid}/invite", T["hrlead"], {"purpose": "fill_profile"})
inv2 = d.get("data") or {}
check("② 重发成功", st == 200 and inv2.get("inviteToken") and inv2["inviteToken"] != inv["inviteToken"], st)
rows = db_query("SELECT COUNT(*) FROM candidate_invite WHERE profile_id=%s AND used_at IS NULL AND revoked_at IS NULL" % cid)
check("② 仅剩 1 条有效邀请", rows[0][0] == 1, f"active={rows[0][0]}")
st, d = api("POST", "/h5/token", None,
            {"inviteToken": inv["inviteToken"], "phone": cphone, "smsCode": "000000"})
check("② 旧 token 换取被拒 401", st == 401, f"{st} {d.get('message')}")

# ---- 3. 权限与边界 ----
st, d = api("POST", f"/talent/{cid}/invite", T["chenchen"], {})
check("③ 员工(talent:read) 调用 403", st == 403, st)

rows = db_query("SELECT id FROM talent_profile WHERE subject_type='employee' AND deleted_at IS NULL ORDER BY id LIMIT 1")
eid = rows[0][0]
st, d = api("POST", f"/talent/{eid}/invite", T["hrlead"], {})
check("③ 在职员工不发链接 400", st == 400, f"{st} {d}")

st, d = api("POST", f"/talent/{cid}/invite", T["hrlead"], {"purpose": "bad_purpose"})
check("③ 非法 purpose 400", st == 400, st)

# 行级：zhangsan（dept_id=2，部门范围）对其他部门候选人应 404
rows = db_query("SELECT dept_id FROM sys_user WHERE username='zhangsan'")
zsan_dept = rows[0][0] if rows else None
rows = db_query(f"SELECT id FROM talent_profile WHERE subject_type='candidate' AND dept_id<>{zsan_dept} "
                "AND deleted_at IS NULL ORDER BY id LIMIT 1")
other_cid = rows[0][0] if rows else None
if other_cid:
    st, d = api("POST", f"/talent/{other_cid}/invite", T["zhangsan"], {})
    check("③ 行级不可见 404", st == 404, f"dept={zsan_dept} target={other_cid} st={st}")
else:
    check("③ 行级不可见 404", False, "无跨部门候选人样本")

# ---- 4. /h5/token 换取链路照常（动态验证码）----
dev_code, detail = issue_dev_code(api, inv2["inviteToken"], cphone, ADMIN, inv2["inviteId"])
check("④ 发码成功且系统消息可见验证码", bool(dev_code), detail)
st, d = api("POST", "/h5/token", None,
            {"inviteToken": inv2["inviteToken"], "phone": cphone, "smsCode": dev_code})
acc = (d.get("data") or {}).get("access_token")
check("④ 新 token 可换取 accessToken", st == 200 and acc, f"{st}")
st, d = api("GET", "/h5/profile", acc)
check("④ 候选人 token 可访问 /h5/profile", st == 200, f"{st}")
st, d = api("POST", "/h5/token", None,
            {"inviteToken": inv2["inviteToken"], "phone": cphone, "smsCode": dev_code})
check("④ 同一链接一次性（用后 40104）", st == 401, f"{st} {d}")

# ---- 5. 审计留痕 ----
st, d = api("GET", "/logs?page=1&page_size=50", T["admin"])
items = (d.get("data") or {}).get("list") or []
inv_logs = [it for it in items
            if (it.get("target_type") or it.get("targetType")) == "talent"
            and str(it.get("target_id") or it.get("targetId")) == str(cid)]
check("⑤ 创建邀请已落审计日志", len(inv_logs) >= 2, f"count={len(inv_logs)}")

print("\n通过 %d 项，失败 %d 项" % (len(OK), len(FAIL)))
if FAIL:
    print("失败清单：")
    for f in FAIL:
        print(" -", f)
