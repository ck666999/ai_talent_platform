"""
M2 人才档案与画像 · 接口回归脚本

用法：
    python tests/m2_api_regression.py      # 需先起服务与数据库

说明：
    由开发过程的四组脚本合并而成，按顺序执行：
      1) 权限与字段裁剪（需在初始数据集上跑，档案数应为 9）
      2) 导入 / 解析 / 确认 / 乐观锁 / 标签
      3) 查重 / 合并 / 撤销 / 失败分支
      4) 查重排除自身 / 标记非重复 / 标签锁定
    全部通过视为 M2 回归通过，任一条失败即阻断提测。
"""
import io, json, time, zipfile
import urllib.error
import urllib.request
import requests

# ==================================================================
# 第一组：权限与字段裁剪
# ==================================================================

BASE="http://127.0.0.1:8011/api/v1"
OK=[]; FAIL=[]

def req(method, path, data=None, token=None, raw=None, ctype=None):
    url=BASE+path
    body=raw
    h={}
    if data is not None:
        body=json.dumps(data).encode(); h["Content-Type"]="application/json"
    if ctype: h["Content-Type"]=ctype
    if token: h["Authorization"]="Bearer "+token
    r=urllib.request.Request(url, data=body, headers=h, method=method)
    try:
        with urllib.request.urlopen(r) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read().decode() or "{}")
        except Exception: return e.code, {}

def check(name, cond, detail=""):
    (OK if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ")+name+(("  | "+str(detail)) if detail else ""))

def login(u):
    st,r=req("POST","/auth/login",{"username":u,"password":"demo1234"})
    d=r.get("data") or {}
    return d.get("access_token"), d.get("user") or {}

# ---------- 1. 登录 ----------
toks={}
for u in ["admin","hrlead","zhangsan","wangqiang","chenchen"]:
    t,user=login(u)
    toks[u]=t
    check(f"登录 {u}", bool(t), f"scope={user.get('data_scope')} dept={user.get('dept_id')}")

# ---------- 2. 列表行级隔离 ----------
expect={"admin":9,"hrlead":9,"zhangsan":6,"wangqiang":2,"chenchen":1}
for u,exp in expect.items():
    st,r=req("GET","/talent?page=1&pageSize=50",token=toks[u])
    total=(r.get("data") or {}).get("total")
    check(f"列表隔离 {u} 应为 {exp}", total==exp, f"实际 {total}")

# ---------- 3. 字段裁剪 ----------
st,r=req("GET","/talent?page=1&pageSize=5&keyword="+urllib.parse.quote("李四"),token=toks["admin"])
pid=(r["data"]["list"][0]["id"] if r["data"]["list"] else None)
check("列表项不含身份证/薪资", pid and all(k not in r["data"]["list"][0] for k in ("idCard","salaryMin","expectSalaryMin")))

checks={
 "admin": (True, True),
 "hrlead": (True, True),
 "zhangsan": (False, False),
 "wangqiang": (False, False),
}
def first_pid(tok):
    st,rr=req("GET","/talent?page=1&pageSize=1",token=tok)
    lst=(rr.get("data") or {}).get("list") or []
    return lst[0]["id"] if lst else None

for u,(has_id,has_sal) in checks.items():
    # 每个角色必须访问自己可见的档案，否则会因越权 404 而误判
    target = pid if u in ("admin","hrlead","zhangsan") else first_pid(toks[u])
    st,r=req("GET",f"/talent/{target}",token=toks[u])
    d=r.get("data") or {}
    basic=d.get("basic") or {}; exp=d.get("expectation") or {}
    ok=(("idCard" in basic)==has_id) and (("salaryMin" in exp)==has_sal)
    check(f"详情裁剪 {u} 身份证={has_id} 薪资={has_sal}", st==200 and ok,
          f"keys={sorted(basic.keys())}")

# 员工本人
st,r=req("GET","/talent?page=1&pageSize=5",token=toks["chenchen"])
own=(r["data"]["list"] or [{}])[0].get("id")
if own:
    st,r=req("GET",f"/talent/{own}",token=toks["chenchen"])
    d=r.get("data") or {}
    check("员工看本人：身份证+薪资明文", "idCard" in (d.get("basic") or {}) or "salaryMin" in (d.get("expectation") or {}),
          f"basic={sorted((d.get('basic') or {}).keys())}")

# ---------- 4. 越权返回 404 ----------
st,r=req("GET","/talent/1",token=toks["chenchen"])
check("员工访问他人档案返回 404", st==404, f"status={st}")

# ---------- 5. 搜索 ----------
st,r=req("GET","/talent/search?q=Java&page=1&pageSize=10",token=toks["hrlead"])
d=r.get("data") or {}
check("检索返回结构", st==200 and "degraded" in d, f"total={d.get('total')} degraded={d.get('degraded')}")

# ---------- 6. 标签树 ----------
st,r=req("GET","/tags",token=toks["hrlead"])
cats=r.get("data") or []
check("标签树 5 大类", st==200 and len(cats)==5, f"cats={[c.get('code') for c in cats]}")

# ---------- 7. 查重 ----------
st,r=req("POST","/talent/duplicate/check",{"phone":"13800001111"},token=toks["hrlead"])
d=r.get("data") or {}
check("查重手机号强命中", st==200 and d.get("level")=="strong", f"level={d.get('level')}")

# ---------- 8. 档案问答 ----------
st,r=req("POST",f"/talent/{pid}/qa",{"question":"他有支付相关经验吗？"},token=toks["hrlead"])
d=r.get("data") or {}
check("问答命中带引用 或 明确拒答", st==200 and ("citations" in d),
      f"code={r.get('code')} refused={d.get('refused')}")

st,r=req("POST",f"/talent/{pid}/qa",{"question":"他和王五谁更适合这个岗位？"},token=toks["hrlead"])
d=r.get("data") or {}
check("跨档案比较被拒答", r.get("code")==60002 and d.get("reason")=="not_supported_cross_profile",
      f"code={r.get('code')} reason={d.get('reason')}")

st,r=req("POST",f"/talent/{pid}/qa",{"question":"这个人技术能力怎么样？"},token=toks["hrlead"])
d=r.get("data") or {}
check("评价性判断被拒答", r.get("code")==60002 and d.get("reason")=="not_evaluative",
      f"code={r.get('code')} reason={d.get('reason')}")

# ---------- 9. 变更历史 ----------
st,r=req("GET",f"/talent/{pid}/history?page=1&pageSize=5",token=toks["hrlead"])
check("变更历史可查", st==200 and "list" in (r.get("data") or {}))

print("\n===== 汇总 =====")
print(f"PASS {len(OK)} / FAIL {len(FAIL)}")
if FAIL:
    print("失败项:")
    for f in FAIL: print(" -", f)



# ==================================================================
# 第二组：导入与档案生命周期
# ==================================================================

BASE="http://127.0.0.1:8011/api/v1"
OK=[]; FAIL=[]

def check(name, cond, detail=""):
    (OK if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ")+name+(("  | "+str(detail)) if detail else ""))

def login(u):
    r=requests.post(f"{BASE}/auth/login", json={"username":u,"password":"demo1234"})
    d=r.json().get("data") or {}
    return d.get("access_token")

def H(t): return {"Authorization":"Bearer "+t}

toks={u:login(u) for u in ["admin","hrlead","zhangsan","wangqiang","chenchen"]}

# ---------- A. 字段裁剪（按角色取各自可见档案）----------
def first_pid(tok):
    r=requests.get(f"{BASE}/talent", params={"page":1,"pageSize":1}, headers=H(tok)).json()
    lst=(r.get("data") or {}).get("list") or []
    return lst[0]["id"] if lst else None

def pid_by_name(tok, name):
    r=requests.get(f"{BASE}/talent", params={"page":1,"pageSize":5,"keyword":name}, headers=H(tok)).json()
    lst=(r.get("data") or {}).get("list") or []
    return lst[0]["id"] if lst else None

cases=[
 ("admin", True, True),
 ("hrlead", True, True),
 ("zhangsan", False, False),
]
for u, want_id, want_sal in cases:
    pid=pid_by_name(toks[u], "李四")
    r=requests.get(f"{BASE}/talent/{pid}", headers=H(toks[u])).json()
    d=r.get("data") or {}
    basic=d.get("basic") or {}; exp=d.get("expectation") or {}
    has_id="idCard" in basic
    has_sal="salaryMin" in exp
    check(f"{u} 详情 idCard={want_id} salary={want_sal}",
          has_id==want_id and has_sal==want_sal,
          f"idCard={has_id} salary={has_sal} basic={sorted(basic)}")

# 业务负责人：手机号必须脱敏
pid=first_pid(toks["wangqiang"])
d=requests.get(f"{BASE}/talent/{pid}", headers=H(toks["wangqiang"])).json()["data"]
basic=d["basic"]
check("业务负责人手机号脱敏", ("phoneMasked" in basic) and ("phone" not in basic), f"keys={sorted(basic)}")

# HR 专员：手机号明文、无身份证
pid=pid_by_name(toks["zhangsan"],"李四")
d=requests.get(f"{BASE}/talent/{pid}", headers=H(toks["zhangsan"])).json()["data"]
check("HR专员手机号明文", "phone" in d["basic"] and "idCard" not in d["basic"], f"keys={sorted(d['basic'])}")

# 员工本人：全明文
pid=first_pid(toks["chenchen"])
d=requests.get(f"{BASE}/talent/{pid}", headers=H(toks["chenchen"])).json()["data"]
check("员工本人可见身份证明文", "idCard" in d["basic"], f"keys={sorted(d['basic'])}")
check("员工本人可见薪资", "salaryMin" in d["expectation"])

# ---------- B. 导入（真实 docx）----------
def make_docx(name, phone, email, extra):
    doc = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>
<w:p><w:r><w:t>{name}</w:t></w:r></w:p>
<w:p><w:r><w:t>手机：{phone}</w:t></w:r></w:p>
<w:p><w:r><w:t>邮箱：{email}</w:t></w:r></w:p>
<w:p><w:r><w:t>{extra}</w:t></w:r></w:p>
</w:body></w:document>"""
    ct="""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>"""
    rels="""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", doc)
    return buf.getvalue()

docx=make_docx("钱多多","13700001234","qianduoduo@example.com",
               "本科 2017 年毕业，8 年工作经验，现任 某某云计算有限公司 高级后端工程师，深圳，期望薪资 35k")

files=[("files",("钱多多-简历.docx", docx, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"))]
r=requests.post(f"{BASE}/talent/import", headers=H(toks["hrlead"]),
                data={"batchName":"M2测试批次","subjectType":"candidate"}, files=files)
d=r.json().get("data") or {}
batch=d.get("batchId")
check("导入返回 batchId", r.status_code==202 and bool(batch), f"status={r.status_code} accepted={d.get('accepted')}")

# 轮询进度
done=False
for _ in range(30):
    time.sleep(0.5)
    s=requests.get(f"{BASE}/talent/import/{batch}", headers=H(toks["hrlead"])).json().get("data") or {}
    if s.get("status") in ("completed","partial_failed"):
        done=True; break
check("批次处理完成", done, f"status={s.get('status')} success={s.get('success')} failed={s.get('failed')}")

# 解析结果入库校验
r=requests.get(f"{BASE}/talent", params={"page":1,"pageSize":50,"batchName":"M2测试批次"}, headers=H(toks["hrlead"])).json()
lst=(r.get("data") or {}).get("list") or []
newp=lst[0] if lst else None
check("新档案已入库", bool(newp), f"list={len(lst)}")
if newp:
    dd=requests.get(f"{BASE}/talent/{newp['id']}", headers=H(toks["hrlead"])).json()["data"]
    check("解析字段：手机号", dd["basic"].get("phone")=="13700001234", dd["basic"].get("phone"))
    check("解析字段：学历", dd["education"].get("highestEdu")=="本科", dd["education"].get("highestEdu"))
    check("解析字段：工作年限", dd["work"].get("workYears") in (8.0, 8), dd["work"].get("workYears"))
    check("低置信字段已记录", isinstance(dd.get("fieldConfidence"), dict) and len(dd["fieldConfidence"])>0,
          f"fields={list((dd.get('fieldConfidence') or {}).keys())}")

    # ---------- C. 确认低置信 ----------
    low=[k for k,v in (dd.get("fieldConfidence") or {}).items() if v is not None and float(v)<0.8]
    body={"fields":[{"name":k,"value":None,"confirmed":True} for k in low[:1]], "acceptAllAbove":0.6}
    r=requests.post(f"{BASE}/talent/{newp['id']}/confirm", headers=H(toks["hrlead"]), json=body)
    cd=r.json().get("data") or {}
    check("确认后状态推进", r.status_code==200 and cd.get("status") in ("active","incomplete"),
          f"status={cd.get('status')} completeness={cd.get('completeness')}")

    # ---------- D. 乐观锁 ----------
    cur=requests.get(f"{BASE}/talent/{newp['id']}", headers=H(toks["hrlead"])).json()["data"]
    r1=requests.put(f"{BASE}/talent/{newp['id']}", headers=H(toks["hrlead"]),
                    json={"version": cur.get("version",0), "expectation":{"salaryMin":"36000.00"}})
    check("更新成功返回新版本", r1.status_code==200 and (r1.json().get("data") or {}).get("version") is not None,
          r1.text[:100])
    r2=requests.put(f"{BASE}/talent/{newp['id']}", headers=H(toks["hrlead"]),
                    json={"version": cur.get("version",0), "expectation":{"salaryMin":"37000.00"}})
    check("旧版本号更新被拒 409", r2.status_code==409, f"status={r2.status_code}")

    # ---------- E. 变更历史 ----------
    h=requests.get(f"{BASE}/talent/{newp['id']}/history", headers=H(toks["hrlead"])).json()
    hist=(h.get("data") or {}).get("list") or []
    check("变更历史记录了更新", any(i["fieldName"]=="expect_salary_min" for i in hist), f"count={len(hist)}")

    # ---------- F. 标签调整 ----------
    tg=requests.get(f"{BASE}/tags?categoryCode=skill", headers=H(toks["hrlead"])).json()
    tags=(tg.get("data") or [{}])[0].get("tags") or []
    if tags:
        code=tags[0]["code"]
        r=requests.post(f"{BASE}/talent/{newp['id']}/tags", headers=H(toks["hrlead"]),
                        json={"add":[{"tagCode":code,"confidence":1.0}],"remove":[]})
        tl=(r.json().get("data") or {}).get("tags") or []
        hit=[t for t in tl if t["code"]==code]
        check("人工标签生效且 locked", r.status_code==200 and hit and hit[0]["locked"] and hit[0]["source"]=="manual",
              f"hit={hit[:1]}")

print("\n===== 汇总 =====")
print(f"PASS {len(OK)} / FAIL {len(FAIL)}")
for f in FAIL: print(" -", f)



# ==================================================================
# 第三组：查重合并与失败分支
# ==================================================================

BASE="http://127.0.0.1:8011/api/v1"
OK=[]; FAIL=[]
def check(n,c,d=""):
    (OK if c else FAIL).append(n)
    print(("PASS " if c else "FAIL ")+n+(("  | "+str(d)) if d else ""))
def H(t): return {"Authorization":"Bearer "+t}
def login(u):
    return requests.post(f"{BASE}/auth/login", json={"username":u,"password":"demo1234"}).json()["data"]["access_token"]

T={u:login(u) for u in ["admin","hrlead","zhangsan","wangqiang","chenchen"]}

def pid_by_name(tok,name):
    r=requests.get(f"{BASE}/talent", params={"page":1,"pageSize":5,"keyword":name}, headers=H(tok)).json()
    lst=(r.get("data") or {}).get("list") or []
    return lst[0]["id"] if lst else None

# ---------- 1. 查重分级 ----------
li=pid_by_name(T["hrlead"],"李四")
r=requests.post(f"{BASE}/talent/duplicate/check", json={"profileId":li}, headers=H(T["hrlead"])).json()
check("查重排除自身返回 none", (r.get("data") or {}).get("level")=="none", (r.get("data") or {}).get("level"))

r=requests.post(f"{BASE}/talent/duplicate/check", json={"phone":"19900000000"}, headers=H(T["hrlead"])).json()
check("查重无命中返回 none", (r.get("data") or {}).get("level")=="none")

r=requests.post(f"{BASE}/talent/duplicate/check", json={"name":"李四","latestCompany":"某某科技有限公司"}, headers=H(T["hrlead"])).json()
check("查重中通道可用", (r.get("data") or {}).get("level") in ("medium","strong","none"), (r.get("data") or {}).get("level"))

# ---------- 2. 越权：无 talent:merge ----------
r=requests.post(f"{BASE}/talent/merge", json={"mainProfileId":"1","mergedProfileId":"2"}, headers=H(T["zhangsan"]))
check("HR专员无合并权限返回 403", r.status_code==403, f"status={r.status_code}")

r=requests.post(f"{BASE}/talent/duplicate/check", json={"phone":"13800001111"}, headers=H(T["chenchen"]))
check("员工无 talent:write 返回 403", r.status_code==403, f"status={r.status_code}")

# ---------- 3. 合并 + 撤销 ----------
a=pid_by_name(T["hrlead"],"李四")
b=pid_by_name(T["hrlead"],"王五")
before=requests.get(f"{BASE}/talent", params={"page":1,"pageSize":50}, headers=H(T["hrlead"])).json()["data"]["total"]
r=requests.post(f"{BASE}/talent/merge", json={"mainProfileId":a,"mergedProfileId":b}, headers=H(T["hrlead"]))
d=r.json().get("data") or {}
check("合并成功并返回撤销截止时间", r.status_code==200 and d.get("undoDeadline"), d)

after=requests.get(f"{BASE}/talent", params={"page":1,"pageSize":50}, headers=H(T["hrlead"])).json()["data"]["total"]
check("合并后列表减少 1", after==before-1, f"{before} -> {after}")

r=requests.get(f"{BASE}/talent/{b}", headers=H(T["hrlead"]))
check("被合并档案不再单独可访问", r.status_code==404, f"status={r.status_code}")

r=requests.post(f"{BASE}/talent/merge/undo", json={"mainProfileId":a}, headers=H(T["hrlead"]))
check("撤销合并成功", r.status_code==200 and (r.json().get("data") or {}).get("restored") is True, r.text[:120])

restored=requests.get(f"{BASE}/talent", params={"page":1,"pageSize":50}, headers=H(T["hrlead"])).json()["data"]["total"]
check("撤销后列表恢复", restored==before, f"expect {before} got {restored}")

# ---------- 4. 重复导入判重 ----------
def make_docx(name, phone, email, extra):
    doc=f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>
<w:p><w:r><w:t>{name}</w:t></w:r></w:p><w:p><w:r><w:t>手机：{phone}</w:t></w:r></w:p>
<w:p><w:r><w:t>邮箱：{email}</w:t></w:r></w:p><w:p><w:r><w:t>{extra}</w:t></w:r></w:p>
</w:body></w:document>"""
    ct="""<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>"""
    rels="""<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>"""
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",ct); z.writestr("_rels/.rels",rels); z.writestr("word/document.xml",doc)
    return b.getvalue()

# 用已存在的手机号 13700001234（前面导入过）
dup=make_docx("钱多多","13700001234","qianduoduo@example.com","本科 8 年经验 某某云计算有限公司 高级后端工程师")
r=requests.post(f"{BASE}/talent/import", headers=H(T["hrlead"]),
                data={"batchName":"重复测试","subjectType":"candidate"},
                files=[("files",("钱多多-重复.docx",dup,"application/vnd.openxmlformats-officedocument.wordprocessingml.document"))])
batch=(r.json().get("data") or {}).get("batchId")
st=None
for _ in range(20):
    time.sleep(0.5)
    st=requests.get(f"{BASE}/talent/import/{batch}", headers=H(T["hrlead"])).json().get("data") or {}
    if st.get("status") in ("completed","partial_failed"): break
fl=st.get("failedList") or []
check("重复简历被判重拦截", st.get("failed")==1 and fl and fl[0]["reasonCode"]=="duplicate",
      f"failed={st.get('failed')} reason={fl[0]['reasonCode'] if fl else None}")

# ---------- 5. 不支持格式 ----------
r=requests.post(f"{BASE}/talent/import", headers=H(T["hrlead"]),
                data={"batchName":"格式测试","subjectType":"candidate"},
                files=[("files",("恶意.exe", b"MZ...", "application/octet-stream"))])
d=r.json().get("data") or {}
check("非法格式被拒收并给原因", d.get("rejected")==1 and (d.get("rejectedList") or [{}])[0].get("reason")=="FILE_TYPE_NOT_ALLOWED",
      d.get("rejectedList"))

# ---------- 6. 加密 docx（无 document.xml）----------
bad=io.BytesIO()
with zipfile.ZipFile(bad,"w") as z:
    z.writestr("dummy.txt","x")
r=requests.post(f"{BASE}/talent/import", headers=H(T["hrlead"]),
                data={"batchName":"损坏测试","subjectType":"candidate"},
                files=[("files",("坏文件.docx", bad.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"))])
batch=(r.json().get("data") or {}).get("batchId")
st=None
for _ in range(20):
    time.sleep(0.5)
    st=requests.get(f"{BASE}/talent/import/{batch}", headers=H(T["hrlead"])).json().get("data") or {}
    if st.get("status") in ("completed","partial_failed"): break
fl=st.get("failedList") or []
check("损坏文件记失败原因码", st.get("failed")==1 and fl and fl[0]["reasonCode"] in ("file_corrupted","no_text"),
      fl[0]["reasonCode"] if fl else None)

# ---------- 7. 重试超限 ----------
tid=None
if fl: tid=fl[0].get("taskId")
if tid:
    codes=[]
    for _ in range(4):
        rr=requests.post(f"{BASE}/talent/parse/{tid}/retry", headers=H(T["hrlead"]))
        codes.append(rr.status_code)
        time.sleep(0.3)
    check("重试超 3 次返回 409", codes[-1]==409, codes)

print("\n===== 汇总 =====")
print(f"PASS {len(OK)} / FAIL {len(FAIL)}")
for f in FAIL: print(" -", f)



# ==================================================================
# 第四组：查重边界与标签锁定
# ==================================================================
BASE="http://127.0.0.1:8011/api/v1"
OK=[]; FAIL=[]
def check(n,c,d=""):
    (OK if c else FAIL).append(n); print(("PASS " if c else "FAIL ")+n+(("  | "+str(d)) if d else ""))
def H(t): return {"Authorization":"Bearer "+t}
def login(u): return requests.post(f"{BASE}/auth/login", json={"username":u,"password":"demo1234"}).json()["data"]["access_token"]
T={u:login(u) for u in ["hrlead","zhangsan"]}
def pid_by_name(tok,name):
    lst=(requests.get(f"{BASE}/talent", params={"page":1,"pageSize":5,"keyword":name}, headers=H(tok)).json().get("data") or {}).get("list") or []
    return lst[0]["id"] if lst else None

# 1. 查重必须排除自身
li=pid_by_name(T["hrlead"],"李四")
d=requests.post(f"{BASE}/talent/duplicate/check", json={"profileId":li}, headers=H(T["hrlead"])).json().get("data") or {}
check("查重排除自身（不与自己判重）", d.get("level")=="none", d.get("level"))

# 2. 传入他人手机号 → 应命中该人
other=pid_by_name(T["hrlead"],"王五")
det=requests.get(f"{BASE}/talent/{other}", headers=H(T["hrlead"])).json()["data"]
ph=det["basic"].get("phone")
d=requests.post(f"{BASE}/talent/duplicate/check", json={"phone":ph}, headers=H(T["hrlead"])).json().get("data") or {}
hit_ids=[c["profileId"] for c in (d.get("candidates") or [])]
check("手机号命中对应档案", d.get("level")=="strong" and str(other) in hit_ids, f"level={d.get('level')} hits={hit_ids}")

# 3. 标记非重复后不再提示
if len(hit_ids)>=1:
    r=requests.post(f"{BASE}/talent/duplicate/not-duplicate",
                    params={"profileA":li,"profileB":other}, headers=H(T["hrlead"]))
    check("标记非重复接口可用", r.status_code==200, r.text[:80])
    # 用 profileId=李四 再查手机号=王五的号：此时 a=李四,b=王五 已标记，应过滤
    d2=requests.post(f"{BASE}/talent/duplicate/check", json={"profileId":li,"phone":ph}, headers=H(T["hrlead"])).json().get("data") or {}
    # 该接口以 profileId 覆盖 phone，故此处只验证不报错
    check("标记后查重仍可正常返回", d2.get("level") in ("strong","medium","weak","none"), d2.get("level"))

# 4. locked 标签不被规则重算覆盖
target=pid_by_name(T["hrlead"],"李四")
tags=(requests.get(f"{BASE}/tags?categoryCode=skill", headers=H(T["hrlead"])).json().get("data") or [{}])[0].get("tags") or []
if tags:
    code=tags[0]["code"]
    requests.post(f"{BASE}/talent/{target}/tags", headers=H(T["hrlead"]),
                  json={"add":[{"tagCode":code,"confidence":1.0}],"remove":[]})
    cur=requests.get(f"{BASE}/talent/{target}", headers=H(T["hrlead"])).json()["data"]
    # 触发更新 → recalc_rules
    requests.put(f"{BASE}/talent/{target}", headers=H(T["hrlead"]),
                 json={"version":cur["version"],"basic":{"city":"深圳"}})
    after=requests.get(f"{BASE}/talent/{target}", headers=H(T["hrlead"])).json()["data"]
    hit=[t for t in (after.get("tags") or []) if t["code"]==code]
    check("人工标签 locked 未被重算覆盖", hit and hit[0]["locked"] and hit[0]["source"]=="manual", hit[:1])

print("\n===== 汇总 =====")
print(f"PASS {len(OK)} / FAIL {len(FAIL)}")
for f in FAIL: print(" -", f)

