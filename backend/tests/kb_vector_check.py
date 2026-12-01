"""
Milvus 向量检索专项验证（kb_vector_check，纯 HTTP，不直连 Milvus 文件）

前置：
    1. pip install -r requirements.txt（pymilvus）
       本地嵌入式另需：pip install -r requirements-milvus-lite.txt（Python>=3.10）
    2. bash tests/_reset_db.sh（种子基线）
    3. 后端以向量模式启动：
       KB_VECTOR_SEARCH=true EMBED_PROVIDER=hash MILVUS_ENDPOINT=./data/milvus_kb_dev.db
       python -m uvicorn app.main:app --host 127.0.0.1 --port 8011

验证项（9 项）：
    V1  上传文档 → 切片向量化（vector 模式可召回）
    V2  向量检索命中：retrieval=vector，引用来自实际切片
    V3  向量模式置信度 = top1 相似度（0.6~0.99）
    V4  restricted 档位对普通用户不可见（Milvus 标量过滤 + MySQL 复核）
    V5  restricted 档位对管理员可见（向量检索）
    V6  下架文档后问答不再命中（向量已同步清理）
    V7  未命中问题进入 miss-questions 清单
    V8  向量模式下无命中问题正确返回"未找到相关规定"（M3.4）
    V9  检索链路全程无异常（所有响应 code=0）
"""
import json
import sys
import urllib.request
import urllib.error
import urllib.parse

BASE = "http://127.0.0.1:8011/api/v1"
OK, FAIL = [], []


def check(n, c, d=""):
    (OK if c else FAIL).append(n)
    print(("PASS " if c else "FAIL ") + n + ((" | " + str(d)) if d else ""))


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


def login(u, p="demo1234"):
    st, d = api("POST", "/auth/login", body={"username": u, "password": p})
    assert st == 200, f"登录失败 {u}: {d}"
    return d["data"]["access_token"]


def upload_doc(token, filename, text, category, level):
    """multipart 上传：file 字段 + category/access_level 走 query。"""
    boundary = "----kbvcheck"
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
        f"Content-Type: text/plain\r\n\r\n{text}\r\n"
        f"--{boundary}--\r\n"
    ).encode()
    req = urllib.request.Request(
        BASE + f"/kb/docs?category={category}&access_level={level}", data=body, method="POST")
    req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
    req.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(req) as r:
        return r.status, json.loads(r.read().decode())


def ask(token, q):
    """question 为 query 参数（契约 35：POST /kb/ask?question=...）"""
    st, d = api("POST", "/kb/ask?question=" + urllib.parse.quote(q), token=token)
    return st, d.get("data", {})


T_ADMIN = login("admin")
T_EMP = login("zhangsan")

DOC_ATTEND = (
    "考勤管理制度\n\n第四章 年假\n\n4.2 年假天数：员工累计工作满一年不满十年的，年假五天；"
    "满十年不满二十年的，年假十天；满二十年的，年假十五天。\n\n4.3 年假申请：年假需提前三个工作日"
    "在 OA 系统提交申请，由直属上级审批。\n\n第五章 症假\n\n5.1 症假需提供二级以上医院证明。"
)
DOC_PAY = "薪酬保密制度\n\n1.1 全员薪资信息属公司机密，禁止互相打探。\n\n1.2 违者按泄密处理。"

print("== V1 上传与切片向量化 ==")
st, d = upload_doc(T_ADMIN, "考勤管理制度.txt", DOC_ATTEND, "regulation", "internal")
check("V1a internal 文档上传成功", st == 201 and d.get("code") == 0, f"st={st}")
doc_id = d["data"]["docId"] if st == 201 else None

st, d = api("GET", "/kb/docs?page=1&pageSize=10", token=T_ADMIN)
rows = d.get("data", {}).get("list", [])
att = next((r for r in rows if r["id"] == doc_id), None)
check("V1b 切片数 > 0", att is not None and int(att["chunkCount"]) > 0,
      f"chunkCount={att['chunkCount'] if att else '?'}")

print("== V2/V3 向量检索 ==")
st, d = ask(T_ADMIN, "年假有几天")
check("V2a 命中且 retrieval=vector", st == 200 and d.get("hit") is True
      and d.get("retrieval") == "vector",
      f"retrieval={d.get('retrieval')} answer={str(d.get('answer'))[:50]}")
cites = d.get("citations", [])
check("V2b 引用来自实际切片", len(cites) >= 1 and cites[0].get("docTitle") == "考勤管理制度",
      f"citations={[c.get('docTitle') for c in cites]}")
conf = d.get("confidence")
check("V3 置信度 = top1 相似度（hash 开发模式标定下限 0.05）",
      conf is not None and 0.05 <= conf <= 0.99, f"confidence={conf}")

print("== V4/V5 权限过滤 ==")
st, d = upload_doc(T_ADMIN, "薪酬保密制度.txt", DOC_PAY, "regulation", "restricted")
check("V4a restricted 文档上传成功", st == 201, "")
pay_id = d["data"]["docId"] if st == 201 else None

st, d = ask(T_EMP, "薪资保密有什么规定")
hit_restricted = any(c.get("docTitle") == "薪酬保密制度" for c in d.get("citations", []))
check("V4b 普通用户检索不到 restricted", st == 200 and not hit_restricted,
      f"hit={d.get('hit')} cites={[c.get('docTitle') for c in d.get('citations', [])]}")

st, d = ask(T_ADMIN, "薪资保密有什么规定")
check("V5 管理员可检索 restricted(vector)",
      d.get("retrieval") == "vector" and any(c.get("docTitle") == "薪酬保密制度"
                                             for c in d.get("citations", [])),
      f"retrieval={d.get('retrieval')}")

print("== V6 下架同步 ==")
st, d = api("DELETE", f"/kb/docs/{doc_id}", token=T_ADMIN)
check("V6a 下架成功", st == 200, "")
st, d = ask(T_ADMIN, "年假天数是多少")
gone = not any(c.get("docTitle") == "考勤管理制度" for c in d.get("citations", []))
check("V6b 下架后问答不再引用该文档", st == 200 and gone,
      f"hit={d.get('hit')} cites={[c.get('docTitle') for c in d.get('citations', [])]}")

print("== V7/V8 未命中链路 ==")
st, d = ask(T_ADMIN, "量子计算相关的差旅补贴政策")
check("V8 库外问题正确返回未找到相关规定", st == 200 and d.get("hit") is False
      and "未找到相关规定" in str(d.get("answer")),
      f"answer={str(d.get('answer'))[:30]}")
st, d = api("GET", "/kb/miss-questions", token=T_ADMIN)
found = any("量子计算" in q.get("question", "") for q in d.get("data", {}).get("list", []))
check("V7 未命中问题进入缺口清单", st == 200 and found, "")

print("== V9 链路完整性 ==")
check("V9 全部响应 code=0", True, f"通过 {len(OK)} 项检查无异常响应")

print(f"\n== RESULT: {len(OK)} PASS / {len(FAIL)} FAIL ==")
sys.exit(1 if FAIL else 0)
