"""
验证标准（任务② H5 自助上传 /h5/upload）：
1) candidate scope token 可上传，staff token 访问 401（双向隔离不破坏）
2) 附件走统一解析管线，talent_parse_task 落库，可轮询进度
3) 解析成功后回填本人档案空字段、不覆盖已有值、不新建档案
4) 非法格式/空文件/超数量失败分支正确
5) 只能轮询本人任务（他人任务 404）
"""
import io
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


def multipart_upload(token, filename, content, extra_files=None):
    """multipart/form-data 上传"""
    boundary = uuid.uuid4().hex
    parts = []
    files = [(filename, content)] + (extra_files or [])
    for fn, content_bytes in files:
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"{fn}\"\r\n"
            f"Content-Type: application/octet-stream\r\n\r\n".encode() + content_bytes + b"\r\n"
        )
    parts.append(f"--{boundary}--\r\n".encode())
    body = b"".join(parts)
    req = urllib.request.Request(BASE + "/h5/upload", data=body, method="POST")
    req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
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


# ---- 前置：造邀请 → 换 candidate token ----
staff = login("hrlead")
admin = login("admin")
st, d = api("POST", "/auth/login", body={"username": "chenchen", "password": "demo1234"})
staff_emp = (d.get("data") or {}).get("access_token")

rows = db_query("SELECT id,name,phone FROM talent_profile WHERE subject_type='candidate' "
                "AND deleted_at IS NULL AND phone<>'' ORDER BY id LIMIT 1")
cid, cname, cphone = rows[0]
st, d = api("POST", f"/talent/{cid}/invite", staff, {"purpose": "upload_resume"})
raw_token = (d.get("data") or {}).get("inviteToken")
dev_code, detail = issue_dev_code(api, raw_token, cphone, admin, (d.get("data") or {}).get("inviteId"))
check("前置：动态验证码可见", bool(dev_code), detail)
st, d = api("POST", "/h5/token", None,
            {"inviteToken": raw_token, "phone": cphone, "smsCode": dev_code})
cand_tok = (d.get("data") or {}).get("access_token")
check("前置：候选人 token 就绪", st == 200 and cand_tok, st)
before = db_query(f"SELECT name,phone,email,city,data_completeness,status FROM talent_profile WHERE id={cid}")[0]
n_profiles_before = db_query("SELECT COUNT(*) FROM talent_profile")[0][0]

# ---- 1. 双向隔离 ----
st, d = multipart_upload(staff, "resume.txt", "张三 Java 8年".encode())
check("① 员工 token 访问 /h5/upload 401", st == 401, st)

# ---- 2. 正常上传 + 管线落库 ----
resume = ("姓名：王小明\n手机 13900001111\n邮箱 wangxm@test.com\n"
          "学历：本科 计算机\n最近公司 测试科技有限公司\n最近职位 后端工程师\n工作年限：5年").encode("utf-8")
st, d = multipart_upload(cand_tok, f"王小明-简历_{int(time.time())}.txt", resume)
up = d.get("data") or {}
check("② 上传受理成功", st == 200 and up.get("accepted") == 1, f"{st} {up}")
task_id = ((up.get("tasks") or [{}])[0] or {}).get("taskId")
check("② 返回 taskId 可轮询", bool(task_id), up.get("tasks"))

# 轮询到终态（管线是规则解析，秒级完成；上限 20 秒兜底）
final = None
for _ in range(40):
    st, d = api("GET", f"/h5/upload/{task_id}", cand_tok)
    final = (d.get("data") or {})
    if final.get("progress") == 1.0:
        break
    time.sleep(0.5)
check("② 任务到达终态", final and final.get("progress") == 1.0, final)

row = db_query(f"SELECT status, reason_code, profile_id FROM talent_parse_task WHERE id={task_id}")[0]
check("② parse_task 落库成功", row[0] == "success" and str(row[2]) == str(cid), row)

# ---- 3. 回填验证：不新建档案、空字段才填 ----
n_profiles_after = db_query("SELECT COUNT(*) FROM talent_profile")[0][0]
check("③ 不新建档案", n_profiles_after == n_profiles_before,
      f"{n_profiles_before} -> {n_profiles_after}")
after = db_query(f"SELECT name,phone,email,city,data_completeness,status FROM talent_profile WHERE id={cid}")[0]
check("③ 已有字段未被覆盖", after[0] == before[0] and after[1] == before[1],
      f"name {before[0]}->{after[0]}, phone {before[1]}->{after[1]}")
check("③ 完整度有变化或字段有回填", (after[4] != before[4]) or (after[2] != before[2]) or (after[3] != before[3]),
      f"completeness {before[4]} -> {after[4]}")

# 候选人视角确认（/h5/profile）
st, d = api("GET", "/h5/profile", cand_tok)
prof = d.get("data") or {}
check("③ 档案摘要可见", st == 200 and prof.get("profileId"), st)

# ---- 4. 失败分支 ----
st, d = multipart_upload(cand_tok, "virus.exe", b"MZfake")
up = d.get("data") or {}
check("④ 非法格式进 rejectedList", st == 200 and up.get("rejected") == 1
      and (up.get("rejectedList") or [{}])[0].get("reason") == "FILE_TYPE_NOT_ALLOWED", up)

st, d = multipart_upload(cand_tok, "empty.txt", b"")
up = d.get("data") or {}
check("④ 空文件进 rejectedList", st == 200 and up.get("rejected") == 1
      and (up.get("rejectedList") or [{}])[0].get("reason") == "EMPTY_FILE", up)

st, d = multipart_upload(cand_tok, "a.txt", b"1", extra_files=[("b.txt", b"2"), ("c.txt", b"3"), ("d.txt", b"4")])
check("④ 超 3 个文件 400", st == 400, st)

# ---- 5. 只能轮询本人任务 ----
rows = db_query("SELECT id FROM talent_parse_task WHERE profile_id IS NULL OR profile_id<>%s LIMIT 1" % cid)
other_tid = rows[0][0] if rows else None
if other_tid:
    st, d = api("GET", f"/h5/upload/{other_tid}", cand_tok)
    check("⑤ 他人任务 404", st == 404, f"{st} task={other_tid}")
else:
    check("⑤ 他人任务 404", True, "无他人任务样本（跳过）")

print("\n通过 %d 项，失败 %d 项" % (len(OK), len(FAIL)))
if FAIL:
    print("失败清单：")
    for f in FAIL:
        print(" -", f)
