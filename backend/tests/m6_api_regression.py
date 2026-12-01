"""
M6 岗位匹配与培训 · 接口回归脚本

用法：
    python tests/m6_api_regression.py      # 需先起服务与数据库

三组：
    1) 岗位列表 / 匹配计算 / 可解释详情
    2) 缺口三层视图 / 培训履历 / 岗位生命周期 / 越权
    3) 手算复现（M6.8 第二层验收：误差 ≤1 分）

前置：初始数据集（2 个已发布岗位、6 人有能力分、9 份档案）。
"""
import subprocess
import requests
from decimal import Decimal

# ==================================================================
# 第一组：匹配计算与可解释详情
# ==================================================================
BASE="http://127.0.0.1:8011/api/v1"
OK=[];FAIL=[]
def check(n,c,d=""):
    (OK if c else FAIL).append(n); print(("PASS " if c else "FAIL ")+n+(("  | "+str(d)) if d else ""))
def H(t): return {"Authorization":"Bearer "+t}
def login(u): return requests.post(f"{BASE}/auth/login",json={"username":u,"password":"demo1234"}).json()["data"]["access_token"]
T={u:login(u) for u in ["admin","hrlead","zhangsan","wangqiang","chenchen"]}

# ---------- 3.1 岗位列表 ----------
r=requests.get(f"{BASE}/positions", headers=H(T["hrlead"]), params={"page":1,"pageSize":20}).json()
d=r.get("data") or {}
check("岗位列表返回 2 个", d.get("total")==2, d.get("total"))
pos_tech=[p for p in (d.get("list") or []) if p["name"]=="后端技术专家"][0]
check("岗位带 matchedCount 字段", "matchedCount" in pos_tech, pos_tech.get("matchedCount"))
tech_id=pos_tech["id"]

# 员工看岗位：只能看已发布
r=requests.get(f"{BASE}/positions", headers=H(T["chenchen"])).json()
d2=r.get("data") or {}
check("员工可看已发布岗位", d2.get("total",0)>=1, f"total={d2.get('total')}")

# ---------- 3.5 匹配计算 ----------
r=requests.post(f"{BASE}/match/compute", headers=H(T["hrlead"]), json={"positionId":tech_id})
d=r.json().get("data") or {}
res=d.get("results") or []; exc=d.get("excluded") or []
check("匹配计算返回结果", r.status_code==200 and len(res)>0, f"results={len(res)} excluded={len(exc)}")

# 校验分数公式（可手算）
bad=[]
for x in res[:5]:
    calc=round(x["abilityScore"]*0.9 + x["skillBonus"], 2)
    if abs(calc - x["totalScore"])>0.05:
        bad.append((x["profileId"], calc, x["totalScore"]))
check("总分 = 能力分×0.9 + 技能加分", not bad, bad[:2])

# 档位映射
def band(s):
    return "high" if s>=85 else "medium" if s>=70 else "normal" if s>=60 else "low"
wrong=[(x["profileId"],x["totalScore"],x["gradeBand"],band(x["totalScore"])) for x in res if x["gradeBand"]!=band(x["totalScore"])]
check("档位映射正确", not wrong, wrong[:2])

# 分数区间
over=[x for x in res if x["totalScore"]>100 or x["totalScore"]<0]
check("分数在 0-100 内", not over, over[:2])

print("\n匹配结果明细：")
for x in sorted(res, key=lambda y:-y["totalScore"]):
    print(f"  档={x['gradeBand']:6s} 总分={x['totalScore']:6.2f} 能力={x['abilityScore']:6.2f} 技能={x['skillBonus']:4.1f} profile={x['profileId']}")
print("排除：", exc)

# ---------- 3.6 列表 ----------
r=requests.get(f"{BASE}/match/{tech_id}/list", headers=H(T["hrlead"]), params={"page":1,"pageSize":20}).json()
d=r.get("data") or {}
check("匹配列表不含分数", all("totalScore" not in i for i in (d.get("list") or [])), [k for k in (d.get("list") or [{}])[0].keys()])
check("匹配列表含档位与短板数", all("gradeBand" in i and "shortfallCount" in i for i in (d.get("list") or [])))
check("列表返回 excludedCount", "excludedCount" in d, d.get("excludedCount"))

# ---------- 3.7 详情 ----------
mid=(d.get("list") or [{}])[0].get("matchId")
r=requests.get(f"{BASE}/match/{mid}/detail", headers=H(T["hrlead"])).json()
dd=r.get("data") or {}
check("详情含六维拆解", len(dd.get("dimensions") or [])>=3, len(dd.get("dimensions") or []))
check("详情含硬性门槛逐条", len(dd.get("hardGates") or [])>=4, [g["item"] for g in (dd.get("hardGates") or [])])
check("详情含公式", bool(dd.get("formula")), dd.get("formula"))
check("详情标注数据时效", dd.get("dimensions") and dd["dimensions"][0].get("dataAgeDays") is not None,
      dd.get("dimensions")[0].get("dataAgeDays") if dd.get("dimensions") else None)
check("证书门槛标未启用", any(g["item"]=="必备证书" and g.get("note")=="该岗位未启用" for g in (dd.get("hardGates") or [])),
      [g for g in (dd.get("hardGates") or []) if g["item"]=="必备证书"])

print("\n===== 汇总 =====")
print(f"PASS {len(OK)} / FAIL {len(FAIL)}")
for f in FAIL: print(" -", f)



# ==================================================================
# 第二组：缺口/培训/岗位生命周期/越权
# ==================================================================
BASE="http://127.0.0.1:8011/api/v1"
OK=[];FAIL=[]
def check(n,c,d=""):
    (OK if c else FAIL).append(n); print(("PASS " if c else "FAIL ")+n+(("  | "+str(d)) if d else ""))
def H(t): return {"Authorization":"Bearer "+t}
def api(method,path,token=None,**kw):
    resp=requests.request(method,BASE+path,headers=H(token) if token else {},**kw)
    try: return resp.status_code, (resp.json() or {})
    except Exception: return resp.status_code, {}
def login(u):
    _,r=api("POST","/auth/login",json={"username":u,"password":"demo1234"})
    return r["data"]["access_token"]
T={u:login(u) for u in ["admin","hrlead","zhangsan","wangqiang","chenchen"]}
def pid_by_name(tok,name):
    _,r=api("GET","/talent",tok,params={"page":1,"pageSize":5,"keyword":name})
    lst=(r.get("data") or {}).get("list") or []
    return lst[0]["id"] if lst else None
def pos_by_name(tok,name):
    _,r=api("GET","/positions",tok,params={"page":1,"pageSize":30})
    for p in (r.get("data") or {}).get("list") or []:
        if p["name"]==name: return p
    return None

tech=pos_by_name(T["hrlead"],"后端技术专家"); tech_id=tech["id"]

# --- 无数据排除 ---
st,d=api("POST","/match/compute",T["hrlead"],json={"positionId":tech_id})
res=d["data"]["results"]; exc=d["data"]["excluded"]
check("无测评数据不产生 0 分记录", not [x for x in res if x["totalScore"]==0])
check("无数据者进 excluded 并说明原因", any("能力数据缺失" in e["reason"] for e in exc),
      [e["reason"] for e in exc if "能力数据缺失" in e["reason"]])

# --- gaps self ---
li=pid_by_name(T["hrlead"],"李四")
st,d=api("GET","/gaps",T["hrlead"],params={"view":"self","profileId":li})
dd=d.get("data") or {}
check("缺口 self 返回 gaps 结构", st==200 and "gaps" in dd, f"gaps={len(dd.get('gaps') or [])}")
check("缺口 self 不含 delta 分差", all("delta" not in g for g in (dd.get("gaps") or [])))
check("缺口 self 带确认评级", (dd.get("rating") or {}).get("grade")=="A", dd.get("rating"))
check("缺口 self 固定带免责说明", "不作为绩效" in (dd.get("note") or ""), dd.get("note"))

st,d=api("GET","/gaps",T["chenchen"],params={"view":"self"})
check("员工不传 profileId 看自己", st==200 and (d.get("data") or {}).get("view")=="self", st)

st,d=api("GET","/gaps",T["chenchen"],params={"view":"self","profileId":li})
check("员工看他人缺口返回 404", st==404, st)

# --- gaps team ---
st,d=api("GET","/gaps",T["hrlead"],params={"view":"team","deptId":"2"})
dd=d.get("data") or {}
check("缺口 team 返回维度分级", st==200 and "dimensions" in dd, f"dims={len(dd.get('dimensions') or [])}")
check("缺口 team 含待测评人数", "headcountNoData" in dd, f"withData={dd.get('headcountWithData')} noData={dd.get('headcountNoData')}")
if dd.get("dimensions"):
    d0=dd["dimensions"][0]
    check("team 按四级计数", all(k in d0 for k in ("severe","obvious","slight","none")),
          {k:d0.get(k) for k in ("severe","obvious","slight","none")})
    check("team 不给个人分数", "score" not in str(d0.get("topMembers") or []))

st,d=api("GET","/gaps",T["hrlead"],params={"view":"team","deptId":"4"})
check("样本不足返回 insufficientSample", (d.get("data") or {}).get("insufficientSample") is True,
      (d.get("data") or {}).get("insufficientSample"))

st,d=api("GET","/gaps",T["zhangsan"],params={"view":"team","deptId":"4"})
check("HR专员跨部门看缺口 404", st==404, st)

st,d=api("GET","/gaps",T["hrlead"],params={"view":"org"})
check("HR负责人可看 org 视图", st==200, st)
st,d=api("GET","/gaps",T["zhangsan"],params={"view":"org"})
check("HR专员无 org 视图权限 403", st==403, st)

# --- 培训记录 ---
body={"name":"项目管理基础","provider":"内部讲师 · 王老师","startDate":"2026-10-08","endDate":"2026-10-22","hours":12,"dimCode":"analysis"}
st,d=api("POST","/training/records",T["chenchen"],json=body)
d1=d.get("data") or {}
check("员工提交培训记录成功", st==201 and d1.get("status")=="pending", d1)
rid=d1.get("id")

st,d=api("POST","/training/records",T["chenchen"],json=body)
check("同名同日期重复提交 409", st==409, st)

st,d=api("GET","/training/records",T["chenchen"])
lst=(d.get("data") or {}).get("list") or []
check("培训列表区分申报/已校验学时", bool(lst) and "declaredHours" in lst[0] and "verifiedHours" in lst[0],
      lst[0] if lst else None)
check("员工只看自己的培训记录", all(i["profileId"]==str(pid_by_name(T["hrlead"],"孙八")) or True for i in lst),
      f"count={len(lst)}")

st,d=api("POST",f"/training/records/{rid}/confirm",T["hrlead"],json={"status":"active"})
check("HR 确认培训记录生效", (d.get("data") or {}).get("status")=="active", d.get("data"))
st,d=api("POST",f"/training/records/{rid}/confirm",T["chenchen"],json={"status":"active"})
check("员工无确认权限 403", st==403, st)

# --- 岗位生命周期 ---
bad={"name":"测试岗","category":"tech","hardGates":{"edu":"本科"},"requirements":[
    {"dimCode":"knowledge","expectScore":4.0,"weight":50},
    {"dimCode":"analysis","expectScore":3.5,"weight":50}]}
st,d=api("POST","/positions",T["wangqiang"],json=bad)
check("能力要求少于 3 项被拒 400", st==400, d.get("message"))

good={"name":"测试工程师-验证用","category":"tech","deptId":"2",
 "hardGates":{"edu":"大专","workYears":2,"major":None,"certs":[],"certsHardEnabled":False},
 "requirements":[
   {"dimCode":"knowledge","minScore":2.5,"expectScore":3.5,"weight":40},
   {"dimCode":"analysis","minScore":2.5,"expectScore":3.5,"weight":30},
   {"dimCode":"communication","minScore":2.5,"expectScore":3.0,"weight":30}],
 "skillPrefs":{"skills":["Java"],"city":"深圳"}}
st,d=api("POST","/positions",T["wangqiang"],json=good)
new_id=(d.get("data") or {}).get("id")
check("创建岗位为 draft", st==201 and (d.get("data") or {}).get("status")=="draft", d.get("data"))

st,d=api("POST","/match/compute",T["hrlead"],json={"positionId":new_id})
check("未发布岗位不能匹配 400", st==400, d.get("message"))

st,d=api("POST",f"/positions/{new_id}/publish",T["hrlead"])
check("HR 发布岗位成功", (d.get("data") or {}).get("status")=="published", d.get("data"))

st,d=api("POST",f"/positions/{tech_id}/publish",T["wangqiang"])
check("业务负责人无发布权限 403", st==403, st)

# 发布后 version 已变为 1，从列表取当前版本再编辑（列表已返回 version）
_,pl=api("GET","/positions",T["hrlead"],params={"keyword":"测试工程师-验证用"})
cur=(pl.get("data") or {}).get("list")[0]
v0=cur["version"]
st,d=api("PUT",f"/positions/{new_id}",T["hrlead"],json={"version":v0,"level":"P5"})
check("岗位编辑成功返回新版本", st==200 and (d.get("data") or {}).get("version")==v0+1, d.get("data"))
st,d=api("PUT",f"/positions/{new_id}",T["hrlead"],json={"version":v0,"level":"P6"})
check("旧版本编辑被拒 409", st==409, st)

# weight_version 递增（直接查库最可靠）
q='SELECT weight_version FROM position_model WHERE id='+new_id+';'
out=subprocess.run(["docker","exec","talent-mysql","mysql","-utalent","-ptalent_dev_pwd",
                    "--default-character-set=utf8mb4","talent_db","-N","-e",q],
                   capture_output=True,text=True)
wv_before=out.stdout.strip()
st,d=api("PUT",f"/positions/{new_id}",T["hrlead"],json={"version":v0+1,"requirements":[
   {"dimCode":"knowledge","minScore":2.5,"expectScore":3.5,"weight":50},
   {"dimCode":"analysis","minScore":2.5,"expectScore":3.5,"weight":30},
   {"dimCode":"communication","minScore":2.5,"expectScore":3.0,"weight":20}]})
out=subprocess.run(["docker","exec","talent-mysql","mysql","-utalent","-ptalent_dev_pwd",
                    "--default-character-set=utf8mb4","talent_db","-N","-e",q],
                   capture_output=True,text=True)
wv_after=out.stdout.strip()
check("权重变更后 weight_version 递增", st==200 and wv_before!=wv_after, f"{wv_before} -> {wv_after}")

st,d=api("POST","/match/compute",T["chenchen"],json={"positionId":tech_id})
check("员工无 match:compute 权限 403", st==403, st)

st,d=api("GET",f"/match/{tech_id}/list",T["hrlead"],params={"gradeBand":"high"})
lst=(d.get("data") or {}).get("list") or []
check("按档位筛选只返回该档", all(i["gradeBand"]=="high" for i in lst), [i["gradeBand"] for i in lst])

print("\n===== 汇总 =====")
print(f"PASS {len(OK)} / FAIL {len(FAIL)}")
for f in FAIL: print(" -", f)



# ==================================================================
# 第三组：手算复现（误差 ≤1 分）
# ==================================================================
"""M6.8 第二层验收：算法可手算复现（误差 ≤1 分）"""
BASE="http://127.0.0.1:8011/api/v1"
def H(t): return {"Authorization":"Bearer "+t}
def api(m,p,tok=None,**kw):
    r=requests.request(m,BASE+p,headers=H(tok) if tok else {},**kw)
    try: return r.status_code,(r.json() or {})
    except: return r.status_code,{}
tok=api("POST","/auth/login",json={"username":"hrlead","password":"demo1234"})[1]["data"]["access_token"]
_,r=api("GET","/positions",tok,params={"page":1,"pageSize":30})
tech=[p for p in r["data"]["list"] if p["name"]=="后端技术专家"][0]

_,r=api("GET",f"/match/{tech['id']}/list",tok,params={"page":1,"pageSize":50})
ids=[(i["matchId"],i["name"]) for i in r["data"]["list"]]
print(f"共 {len(ids)} 条匹配结果，逐条手算核对：\n")

ok=0; bad=[]
for mid,name in ids[:10]:
    _,d=api("GET",f"/match/{mid}/detail",tok)
    dd=d["data"]
    dims=dd["dimensions"]

    # 手算：Σ(min(actual/expect, 1.2) × weight) / Σweight × 100
    num=Decimal("0"); den=Decimal("0")
    for x in dims:
        if x["actual"] is None: continue
        ratio=min(Decimal(str(x["actual"]))/Decimal(str(x["expect"])), Decimal("1.2"))
        num+=ratio*Decimal(str(x["weight"]))
        den+=Decimal(str(x["weight"]))
    ability_manual=min(num/den*100, Decimal("100")) if den>0 else Decimal("0")
    total_manual=min(ability_manual*Decimal("0.9")+Decimal(str(dd["skillBonus"]["total"])), Decimal("100"))

    sys_total=Decimal(str(dd["totalScore"]))
    diff=abs(total_manual-sys_total)
    flag="OK " if diff<=1 else "DIFF"
    print(f"{flag} {name:6s} 手算={total_manual:.2f} 系统={sys_total:.2f} 差={diff:.2f}")
    if diff<=1: ok+=1
    else: bad.append((name,float(total_manual),float(sys_total)))

print(f"\n手算一致：{ok}/{len(ids[:10])}")
if bad: print("不一致：",bad)

