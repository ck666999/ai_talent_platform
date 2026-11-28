"""
验证标准（任务 #59 H5 上传幂等）：
1) 同一 Idempotency-Key 重复上传：返回首次响应（同 batchId/taskIds），库中不新增文件与解析任务
2) 不同 key：正常新增（幂等不误伤）
3) 无 key（旧行为兼容）：正常新增
4) 既有 h5 上传/解析行为不受影响（由 h5_upload_check.py 全量回归兜底）
"""
import json
import os
import time
import urllib.request
import urllib.error
import uuid

os.environ["NO_PROXY"] = "*"
import pymysql
from sms_test_helper import issue_dev_code

BASE = "http://127.0.0.1:8013/api/v1"
OK, FAIL = [], []


def check(n, c, d=""):
    (OK if c else FAIL).append(n)
    print(("PASS " if c else "FAIL ") + n + (("  | " + str(d)) if d else ""))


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


def db_query(sql):
    conn = pymysql.connect(host="127.0.0.1", port=3306, user="root",
                           password="123456", database="talent_db", charset="utf8mb4")
    with conn.cursor() as cur:
        cur.execute(sql)
        rows = cur.fetchall()
    conn.close()
    return rows


def upload(token, filename, content, idem_key=None):
    boundary = uuid.uuid4().hex
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"{filename}\"\r\n"
        f"Content-Type: application/octet-stream\r\n\r\n".encode() + content + b"\r\n"
        + f"--{boundary}--\r\n".encode()
    )
    req = urllib.request.Request(BASE + "/h5/upload", data=body, method="POST")
    req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
    req.add_header("Authorization", "Bearer " + token)
    if idem_key:
        req.add_header("Idempotency-Key", idem_key)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw or "{}")
        except Exception:
            return e.code, {"raw": raw}


def counts(cid):
    tasks = db_query(f"SELECT COUNT(*) FROM talent_parse_task WHERE profile_id={cid}")[0][0]
    files = db_query(f"SELECT COUNT(*) FROM talent_file WHERE profile_id={cid}")[0][0]
    return int(tasks), int(files)


# ---- 前置：邀请 → candidate token ----
st, d = api("POST", "/auth/login", body={"username": "hrlead", "password": "demo1234"})
staff = d["data"]["access_token"]
st, d = api("POST", "/auth/login", body={"username": "admin", "password": "demo1234"})
admin = d["data"]["access_token"]
rows = db_query("SELECT id,name,phone FROM talent_profile WHERE subject_type='candidate' "
                "AND deleted_at IS NULL AND phone<>'' ORDER BY id LIMIT 1")
cid, cphone = rows[0][0], rows[0][2]
st, d = api("POST", f"/talent/{cid}/invite", staff, {"purpose": "upload_resume"})
raw_token = d["data"]["inviteToken"]
dev_code, detail = issue_dev_code(api, raw_token, cphone, admin, d["data"].get("inviteId"))
check("前置：动态验证码可见", bool(dev_code), detail)
st, d = api("POST", "/h5/token", None, {"inviteToken": raw_token, "phone": cphone, "smsCode": dev_code})
cand_tok = d["data"]["access_token"]
check("前置：候选人 token 就绪", st == 200 and cand_tok, f"profile={cid}")

resume = "姓名：王小明\n电话：13800000000\n本科 计算机科学与技术\n5 年 Python 后端经验".encode()
t0, f0 = counts(cid)

# ---- 1. 首次上传（key=K1）----
K1 = str(uuid.uuid4())
st1, r1 = upload(cand_tok, f"idem-test-{int(time.time())}.txt", resume, K1)
d1 = r1.get("data") or {}
check("首次上传成功", st1 == 200 and d1.get("accepted") == 1, f"tasks={d1.get('taskIds')}")
t1, f1 = counts(cid)
check("首次上传落库：文件+任务各 +1", (t1, f1) == (t0 + 1, f0 + 1), f"tasks {t0}->{t1} files {f0}->{f1}")

# ---- 2. 同 key 重试（模拟网络重试/连点）----
st2, r2 = upload(cand_tok, f"idem-test-{int(time.time())}.txt", resume, K1)
d2 = r2.get("data") or {}
same_batch = d1.get("batchId") == d2.get("batchId")
same_tasks = d1.get("taskIds") == d2.get("taskIds")
check("同 key 重试返回首次响应（同 batchId/taskIds）", st2 == 200 and same_batch and same_tasks,
      f"batch1={d1.get('batchId')} batch2={d2.get('batchId')}")
t2, f2 = counts(cid)
check("重试后库中无新增（不重复落文件/任务）", (t2, f2) == (t1, f1), f"tasks {t1}->{t2} files {f1}->{f2}")

# ---- 3. 不同 key：正常新增，幂等不误伤 ----
st3, r3 = upload(cand_tok, f"idem-test2-{int(time.time())}.txt", resume, str(uuid.uuid4()))
d3 = r3.get("data") or {}
check("不同 key 正常新增", st3 == 200 and d3.get("batchId") != d1.get("batchId"), f"batch={d3.get('batchId')}")
t3, _ = counts(cid)
check("不同 key 落库任务数 +1", t3 == t2 + 1, f"tasks {t2}->{t3}")

# ---- 4. 无 key：保持旧行为 ----
st4, r4 = upload(cand_tok, f"idem-test3-{int(time.time())}.txt", resume)
check("无 key 请求照常处理（旧行为兼容）", st4 == 200 and (r4.get("data") or {}).get("accepted") == 1, st4)

# ---- 5. 幂等快照落库 ----
# 带 key 的调用共 3 次：K1 首次落 1 条；K1 重试命中快照不新增；K2 落 1 条 → 共 2 条
n_snap = db_query(f"SELECT COUNT(*) FROM sys_idempotency WHERE endpoint='h5.self_upload'")[0][0]
check("幂等快照写入 sys_idempotency（K1×2 次调用=1 条 + K2=1 条 → 共 2 条）", int(n_snap) == 2, f"n={n_snap}")

print(f"\n== RESULT: {len(OK)} PASS / {len(FAIL)} FAIL ==")
exit(1 if FAIL else 0)
