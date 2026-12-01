"""验证 P1-7（候选人审计主体不串号）与 P1-8（一次性链接的准确提示）。

依赖：后端 8011 在跑、库为干净基线。
"""
import json
import time
import urllib.error
import urllib.request
import uuid

import pymysql
from sms_test_helper import issue_dev_code

API = "http://127.0.0.1:8013/api/v1"
OK, FAIL = [], []


def check(name, cond, detail=""):
    (OK if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f"  | {detail}" if detail else ""))


def api(method, path, token=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method)
    if data:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw or b"{}")
        except Exception:
            return e.code, {"raw": raw.decode(errors="ignore")}


def login(u, p="demo1234"):
    st, d = api("POST", "/auth/login", body={"username": u, "password": p})
    return (d.get("data") or {}).get("access_token")


def upload(token, filename, content):
    boundary = "----b" + uuid.uuid4().hex
    body = b""
    body += f"--{boundary}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"{filename}\"\r\n".encode()
    body += b"Content-Type: text/plain\r\n\r\n" + content + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    req = urllib.request.Request(API + "/h5/upload", data=body, method="POST")
    req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
    req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw or b"{}")
        except Exception:
            return e.code, {"raw": raw.decode(errors="ignore")}


def db():
    return pymysql.connect(host="127.0.0.1", port=3306, user="root",
                           password="123456", database="talent_db", charset="utf8mb4")


def rows(sql, args=None):
    c = db()
    with c.cursor() as cur:
        cur.execute(sql, args or ())
        r = cur.fetchall()
    c.close()
    return r


hr = login("hrlead")
admin = login("admin")
check("前置：hrlead 登录", bool(hr))

st, d = api("GET", "/talent?subjectType=candidate&page=1&pageSize=10", hr)
cands = (d.get("data") or {}).get("list") or []
cid = cands[0]["id"] if cands else None
check("前置：有候选人样本", cid is not None, f"cid={cid}")

# ---------- P1-8：一次性链接的准确提示 ----------
st, d = api("POST", f"/talent/{cid}/invite", hr, {"purpose": "upload_resume"})
inv = d.get("data") or {}
check("邀请创建成功", st == 200 and bool(inv.get("inviteToken")), f"st={st}")

dev_code, detail = issue_dev_code(api, inv.get("inviteToken"), inv.get("phone"), admin, inv.get("inviteId"))
check("邀请动态验证码可见", bool(dev_code), detail)
body = {"inviteToken": inv.get("inviteToken"), "phone": inv.get("phone"), "smsCode": dev_code}
st, d1 = api("POST", "/h5/token", body=body)
cand_tok = (d1.get("data") or {}).get("access_token")
check("首次兑换成功", st == 200 and bool(cand_tok), f"st={st}")

st, d2 = api("POST", "/h5/token", body=body)
msg = d2.get("message") or ""
code = (d2.get("data") or {}).get("code") or d2.get("code")
check("二次兑换被拒 401", st == 401, f"st={st}")
check("提示为「已被使用」而非笼统失效", "已被使用" in msg, f"message={msg!r}")

# ---------- P1-7：候选人操作不串号 ----------
resume = ("姓名：王小明\n手机 13900001111\n邮箱 wangxm@test.com\n"
          "本科 计算机科学与技术\n最近公司 测试科技\n最近职位 后端工程师\n工作年限 5").encode()
st, d3 = upload(cand_tok, f"resume_{int(time.time())}.txt", resume)
check("候选人上传成功", st == 200, f"st={st} {str(d3)[:120]}")

time.sleep(2)  # 审计走线程池异步落库

cand_logs = rows(
    "SELECT user_id, action, module, target_type, target_id, result "
    "FROM sys_operation_log WHERE target_type='h5_candidate' ORDER BY id DESC LIMIT 5")
check("候选人操作已落审计", len(cand_logs) >= 1, f"{cand_logs}")
check("候选人记录的 user_id 为空（不串到员工）",
      all(r[0] is None for r in cand_logs), f"{[r[0] for r in cand_logs]}")
check("候选人记录的 target_id = profile_id",
      any(r[4] == int(cid) for r in cand_logs), f"cid={cid} ids={[r[4] for r in cand_logs]}")
check("候选人上传动作记为 create",
      any(r[1] == "create" for r in cand_logs), f"{[r[1] for r in cand_logs]}")

staff_logs = rows(
    "SELECT user_id, action, target_type FROM sys_operation_log "
    "WHERE target_type='talent' AND user_id IS NOT NULL ORDER BY id DESC LIMIT 3")
check("员工操作仍带 user_id（未受影响）", len(staff_logs) >= 1, f"{staff_logs}")

# 学生/员工 token 不能访问 H5（隔离未被破坏）
st, _ = api("GET", "/h5/profile", hr)
check("员工 token 访问 /h5/profile 仍 401", st == 401, f"st={st}")

print("\n通过 %d 项，失败 %d 项" % (len(OK), len(FAIL)))
if FAIL:
    print("失败清单：")
    for f in FAIL:
        print(" -", f)
