"""
M5 智能测评 · 接口回归脚本

用法：
    python tests/m5_api_regression.py      # 需先起服务与数据库

两组：
    1) 全链路：题库 → 组卷 → 发起 → 答题 → 判分 → 复核 → 评级 → M6 联动
    2) 边界与异常：纯客观题、全错、超时、超满分、漏给分、overdue、跨部门

前置：初始数据集（17 道题、9 份档案、2 个已发布岗位）。
"""
import subprocess
from datetime import datetime, timedelta
import requests

# ==================================================================
# 第一组：M5 全链路
# ==================================================================
BASE="http://127.0.0.1:8011/api/v1"
OK=[];FAIL=[]
def check(n,c,d=""):
    (OK if c else FAIL).append(n); print(("PASS " if c else "FAIL ")+n+(("  | "+str(d)) if d else ""))
def H(t): return {"Authorization":"Bearer "+t}
def api(m,p,tok=None,**kw):
    r=requests.request(m,BASE+p,headers=H(tok) if tok else {},**kw)
    try: return r.status_code,(r.json() or {})
    except: return r.status_code,{}
def login(u): return api("POST","/auth/login",json={"username":u,"password":"demo1234"})[1]["data"]["access_token"]
T={u:login(u) for u in ["admin","hrlead","zhangsan","wangqiang","chenchen"]}

# ---------- 45 题库列表 ----------
st,d=api("GET","/exam/questions",T["hrlead"],params={"page":1,"pageSize":50})
qq=(d.get("data") or {}).get("list") or []
check("题库列表返回 17 题", (d.get("data") or {}).get("total")==17, (d.get("data") or {}).get("total"))
check("题目含 dimCode 与 score", all("dimCode" in q and "score" in q for q in qq), qq[0] if qq else None)

st,d=api("GET","/exam/questions",T["chenchen"])
check("员工无 exam:question 权限 403", st==403, st)

# ---------- 46 新增题目 ----------
newq={"category":"tech","qtype":"single","difficulty":"easy","stem":"Python 中用于定义函数的关键字是？",
      "answer":"A","knowledgePoint":"Python","dimCode":"knowledge","score":5,
      "options":[{"key":"A","content":"def"},{"key":"B","content":"func"},{"key":"C","content":"function"},{"key":"D","content":"lambda"}]}
st,d=api("POST","/exam/questions",T["hrlead"],json=newq)
newq_id=(d.get("data") or {}).get("id")
check("新增题目成功", st==201 and newq_id, d.get("data"))

bad={"category":"tech","qtype":"single","difficulty":"easy","stem":"没有答案的题","options":[{"key":"A","content":"x"},{"key":"B","content":"y"}]}
st,d=api("POST","/exam/questions",T["hrlead"],json=bad)
check("客观题缺答案被拒 400", st==400, d.get("message"))

# ---------- 47 组卷 ----------
st,d=api("POST","/exam/papers/generate",T["hrlead"],json={"category":"tech","questionCount":10})
d=d.get("data") or {}
check("组卷返回 paperId", st==200 and d.get("paperId"), d)
check("组卷按 5:3:2 分配", (d.get("composition") or {}).get("easy")==5 and (d.get("composition") or {}).get("medium")==3,
      d.get("composition"))
check("组卷含主观题（需复核）", (d.get("composition") or {}).get("subjective",0)>=1, d.get("composition"))
paper_id=d.get("paperId")

# ---------- 48 发起测评 ----------
li=[p for p in (api("GET","/talent",T["hrlead"],params={"keyword":"王五"})[1].get("data") or {}).get("list") or []][0]["id"]
st,d=api("POST","/exam/tasks",T["hrlead"],json={"batchName":"2026Q4能力测评","paperId":paper_id,"profileIds":[li]})
d=d.get("data") or {}
task=(d.get("created") or [{}])[0]
check("发起测评返回链接", st==201 and task.get("taskId"), d)
task_id=task.get("taskId")

# 90 天冷却
st,d=api("POST","/exam/tasks",T["hrlead"],json={"batchName":"重复发起","paperId":paper_id,"profileIds":[li]})
check("90 天内重复发起被拒", (d.get("data") or {}).get("skipped") and not (d.get("data") or {}).get("created"),
      (d.get("data") or {}).get("skipped"))

# force 跳过冷却
st,d=api("POST","/exam/tasks",T["hrlead"],json={"batchName":"HR指派重测","paperId":paper_id,"profileIds":[li],"force":True})
check("force=true 可跳过冷却", bool((d.get("data") or {}).get("created")), (d.get("data") or {}).get("created"))

# ---------- 49 链接 ----------
st,d=api("GET",f"/exam/tasks/{task_id}/link",T["hrlead"])
lk=d.get("data") or {}
check("获取答题链接", st==200 and lk.get("token"), lk.get("status"))
token=lk.get("token")

# ---------- 50 提交答卷（不带 token 认证）----------
# 拿试卷题目，构造答案：客观题全对，主观题写一段
_,pr=api("GET","/exam/questions",T["hrlead"],params={"page":1,"pageSize":100})
allq=(pr.get("data") or {}).get("list") or []
# 从库里取 paper 的题目
out=subprocess.run(["docker","exec","talent-mysql","mysql","-utalent","-ptalent_dev_pwd",
                    "--default-character-set=utf8mb4","talent_db","-N","-e",
                    f"SELECT question_ids FROM exam_paper WHERE id={paper_id};"],capture_output=True,text=True)
ids=eval(out.stdout.strip())
detail=[]
for qid in ids:
    out=subprocess.run(["docker","exec","talent-mysql","mysql","-utalent","-ptalent_dev_pwd",
                        "--default-character-set=utf8mb4","talent_db","-N","-e",
                        f"SELECT qtype,answer,score FROM exam_question WHERE id={qid};"],capture_output=True,text=True)
    t,a,s=out.stdout.strip().split("\t")
    detail.append((qid,t,a,float(s)))

answers=[]
subjective_q=[]
for qid,qt,ans,sc in detail:
    if qt=="subjective":
        subjective_q.append(qid)
        answers.append({"questionId":str(qid),"answer":"先止损再取证：限流降级、扩容、导出堆栈与GC日志，定位泄漏点后修复并回归验证，全过程同步业务方。"})
    else:
        answers.append({"questionId":str(qid),"answer":ans})

st,d=api("POST",f"/exam/tasks/{task_id}/submit",None,
         json={"token":token,"answers":answers,"durationSec":1800,"switchCount":2})
d=d.get("data") or {}
check("提交答卷成功", st==200, d.get("message") if not d else "")
check("客观题自动判分", d.get("autoScore",0)>0, f"autoScore={d.get('autoScore')}")
check("含主观题进入待复核", d.get("status")=="reviewing" and d.get("needsReview"), d.get("status"))
check("切屏次数被记录", d.get("switchCount")==2, d.get("switchCount"))

# 重复提交
st,d=api("POST",f"/exam/tasks/{task_id}/submit",None,json={"token":token,"answers":[]})
check("重复提交被拒 409", st==409, st)

# 无效 token
st,d=api("POST",f"/exam/tasks/{task_id}/submit",None,json={"token":"invalid-token","answers":[]})
check("无效 token 返回 401", st==401, st)

# ---------- 51 待复核 ----------
st,d=api("GET","/exam/reviews",T["hrlead"])
d=d.get("data") or {}
check("待复核列表含该任务", any(i["taskId"]==task_id for i in (d.get("list") or [])), f"total={d.get('total')}")
item=[i for i in (d.get("list") or []) if i["taskId"]==task_id][0]
check("待复核显示 AI 初评分", item.get("aiDraftScore") is not None, item)
check("待复核显示主观题数量", item.get("subjectiveCount",0)>=1, item.get("subjectiveCount"))

# ---------- 52 提交复核 ----------
scores=[]
for qid in subjective_q:
    # 先按满分给，模拟"复核人认可 AI 判断但做了微调"
    for q2,qt,ans,sc in detail:
        if q2==qid:
            scores.append({"questionId":str(qid),"score":sc*0.7,"reason":"要点覆盖不全，扣 30%"})
st,d=api("POST",f"/exam/reviews/{task_id}/score",T["hrlead"],json={"scores":scores,"reason":"复核完成"})
d=d.get("data") or {}
check("提交复核生成评级", st==200 and d.get("ratingId"), d)
check("复核后状态 scored", d.get("sysGrade") in ("S","A","B","C","D"), d.get("sysGrade"))
check("生成六维能力分", len(d.get("abilityScores") or {})>=3, d.get("abilityScores"))

# 未给分的主观题应被拒
_,dd=api("GET",f"/exam/tasks/{task_id}/link",T["hrlead"])
check("复核后链接状态变为 scored", (dd.get("data") or {}).get("status")=="scored", (dd.get("data") or {}).get("status"))

# ---------- 53 确认评级 ----------
rid=d.get("ratingId")
st,d2=api("POST",f"/exam/ratings/{rid}/confirm",T["hrlead"],json={})
check("确认评级沿用系统评级", st==200 and (d2.get("data") or {}).get("finalGrade")==d.get("sysGrade"), d2.get("data"))

# 改成不同等级但没填理由 → 400
st,d3=api("POST",f"/exam/ratings/{rid}/confirm",T["hrlead"],json={"grade":"S" if d.get("sysGrade")!="S" else "D"})
check("改评级未填理由被拒 400", st==400, d3.get("message"))

# ---------- 54 评级列表 ----------
st,d=api("GET","/exam/ratings",T["hrlead"])
rr=(d.get("data") or {}).get("list") or []
check("评级列表返回双轨字段", bool(rr) and all("sysGrade" in x and "finalGrade" in x for x in rr), rr[:1])

# 员工无权看评级列表
st,d=api("GET","/exam/ratings",T["chenchen"])
check("员工无 exam:rating 权限 403", st==403, st)

# ---------- M6 联动：新能力分是否被 M6 读到 ----------
_,pos=api("GET","/positions",T["hrlead"],params={"page":1,"pageSize":30})
tech=[p for p in pos["data"]["list"] if p["name"]=="后端技术专家"][0]
st,mm=api("POST","/match/compute",T["hrlead"],json={"positionId":tech["id"],"profileIds":[li]})
res=(mm.get("data") or {}).get("results") or []
exc=(mm.get("data") or {}).get("excluded") or []
check("M5 测评后该人可参与 M6 匹配", bool(res) or any("能力数据缺失" not in e["reason"] for e in exc),
      {"results":len(res),"excluded":exc})

print("\n===== 汇总 =====")
print(f"PASS {len(OK)} / FAIL {len(FAIL)}")
for f in FAIL: print(" -", f)



# ==================================================================
# 第二组：边界与异常
# ==================================================================
BASE="http://127.0.0.1:8011/api/v1"
OK=[];FAIL=[]
def check(n,c,d=""):
    (OK if c else FAIL).append(n); print(("PASS " if c else "FAIL ")+n+(("  | "+str(d)) if d else ""))
def H(t): return {"Authorization":"Bearer "+t}
def api(m,p,tok=None,**kw):
    r=requests.request(m,BASE+p,headers=H(tok) if tok else {},**kw)
    try: return r.status_code,(r.json() or {})
    except: return r.status_code,{}
def login(u): return api("POST","/auth/login",json={"username":u,"password":"demo1234"})[1]["data"]["access_token"]
T={u:login(u) for u in ["hrlead","zhangsan","chenchen"]}
def sql(q):
    return subprocess.run(["docker","exec","talent-mysql","mysql","-utalent","-ptalent_dev_pwd",
                           "--default-character-set=utf8mb4","talent_db","-N","-B","-e",q],
                          capture_output=True,text=True).stdout.strip()

def paper_questions(pid):
    ids=eval(sql(f"SELECT question_ids FROM exam_paper WHERE id={pid};"))
    rows=sql(f"SELECT id,qtype,answer FROM exam_question WHERE id IN ({','.join(map(str,ids))});")
    info={}
    for line in rows.split("\n"):
        if not line.strip(): continue
        a=line.split("\t")
        info[int(a[0])]={"qtype":a[1],"answer":a[2]}
    return ids, info

def make_and_submit(paper_id, profile_name, batch, subjective_answer="先止损再取证，限流降级扩容，导出堆栈与GC日志定位泄漏点，修复后回归验证。", all_correct=True):
    pid=sql(f"SELECT id FROM talent_profile WHERE name='{profile_name}';")
    st,d=api("POST","/exam/tasks",T["hrlead"],json={"batchName":batch,"paperId":paper_id,"profileIds":[pid],"force":True})
    tid=(d.get("data") or {}).get("created",[{}])[0].get("taskId")
    if not tid: return None,None,None
    tk=api("GET",f"/exam/tasks/{tid}/link",T["hrlead"])[1]["data"]["token"]
    ids,info=paper_questions(paper_id)
    ans=[]
    for q in ids:
        if info[q]["qtype"]=="subjective":
            ans.append({"questionId":str(q),"answer":subjective_answer})
        else:
            ans.append({"questionId":str(q),"answer":info[q]["answer"] if all_correct else "Z"})
    st,d=api("POST",f"/exam/tasks/{tid}/submit",None,json={"token":tk,"answers":ans})
    return tid, tk, d.get("data") or {}

# ---------- 1 纯客观题 ----------
p1=api("POST","/exam/papers/generate",T["hrlead"],json={"category":"tech","questionCount":6,"includeSubjective":False})[1]["data"]["paperId"]
c=api("POST","/exam/papers/generate",T["hrlead"],json={"category":"tech","questionCount":6,"includeSubjective":False})[1]["data"]["composition"]
check("纯客观题组卷不含主观题", c.get("subjective")==0, c)
tid,_,d=make_and_submit(p1,"赵六","纯客观题测试")
check("全客观题提交后直接 scored", d.get("status")=="scored" and not d.get("needsReview"), d.get("status"))
check("全客观题直接生成评级", bool((d.get("scoring") or {}).get("sysGrade")), d.get("scoring"))

# ---------- 2 全错答案 → 低分 ----------
p2=api("POST","/exam/papers/generate",T["hrlead"],json={"category":"tech","questionCount":5,"includeSubjective":False})[1]["data"]["paperId"]
tid2,_,d2=make_and_submit(p2,"陈七","全错测试",all_correct=False)
check("全错答案得 0 分且低档", d2.get("autoScore")==0 and (d2.get("scoring") or {}).get("sysGrade")=="D",
      {"auto":d2.get("autoScore"),"grade":(d2.get("scoring") or {}).get("sysGrade")})

# ---------- 3 超时提交 ----------
past=(datetime.now()-timedelta(hours=1)).isoformat()
pid9=sql("SELECT id FROM talent_profile WHERE name='周九';")
st,d=api("POST","/exam/tasks",T["hrlead"],json={"batchName":"超时测试","paperId":p1,"profileIds":[pid9],"deadlineAt":past,"force":True})
t3=(d.get("data") or {}).get("created",[{}])[0].get("taskId")
tk3=api("GET",f"/exam/tasks/{t3}/link",T["hrlead"])[1]["data"]["token"]
st,d=api("POST",f"/exam/tasks/{t3}/submit",None,json={"token":tk3,"answers":[]})
check("超截止时间提交被拒 409", st==409, d.get("message"))

# ---------- 4 造待复核任务 ----------
p3=api("POST","/exam/papers/generate",T["hrlead"],json={"category":"tech","questionCount":8})[1]["data"]["paperId"]
t4,_,d4=make_and_submit(p3,"孙八","待复核测试")
check("造出待复核任务", d4.get("status")=="reviewing", d4.get("status"))

# ---------- 5 复核超满分 ----------
_,rv=api("GET","/exam/reviews",T["hrlead"])
items=(rv.get("data") or {}).get("list") or []
rid_task=items[0]["taskId"] if items else None
qid=sql(f"SELECT question_id FROM exam_answer WHERE task_id={rid_task} AND auto_scored=0 LIMIT 1;")
full=float(sql(f"SELECT score FROM exam_question WHERE id={qid};"))
st,d=api("POST",f"/exam/reviews/{rid_task}/score",T["hrlead"],json={"scores":[{"questionId":qid,"score":full+10}]})
check("复核分数超满分被拒 400", st==400, d.get("message"))

# ---------- 6 只给部分主观题分 → 400 ----------
qids=[r for r in sql(f"SELECT question_id FROM exam_answer WHERE task_id={rid_task} AND auto_scored=0;").split("\n") if r]
st,d=api("POST",f"/exam/reviews/{rid_task}/score",T["hrlead"],json={"scores":[{"questionId":qids[0],"score":5}]})
check("主观题未全部给分被拒 400", st==400 and "未" in (d.get("message") or ""), d.get("message"))

# ---------- 7 overdue ----------
sql("UPDATE exam_task SET submitted_at = DATE_SUB(NOW(), INTERVAL 60 HOUR) WHERE status='reviewing';")
_,rv=api("GET","/exam/reviews",T["hrlead"],params={"onlyOverdue":True})
items=(rv.get("data") or {}).get("list") or []
check("超 48h 待复核标记 overdue", len(items)>=1 and all(i["overdue"] for i in items),
      [(i["taskId"],i["reviewWaitHours"]) for i in items])
check("overdueCount 与列表一致", (rv.get("data") or {}).get("overdueCount")==len(items), (rv.get("data") or {}).get("overdueCount"))

# ---------- 8 HR 专员跨部门 ----------
st,d=api("GET","/exam/reviews",T["zhangsan"])
lst=(d.get("data") or {}).get("list") or []
check("HR专员待复核限本部门", all(
    sql(f"SELECT dept_id FROM talent_profile WHERE id={i['profileId']};")=="2" for i in lst), f"items={len(lst)}")

# ---------- 9 404 / 非法等级 ----------
check("不存在任务返回 404", api("GET","/exam/tasks/999999/link",T["hrlead"])[0]==404)
rid=sql("SELECT id FROM exam_rating WHERE final_grade IS NULL LIMIT 1;")
if rid:
    st,d=api("POST",f"/exam/ratings/{rid}/confirm",T["hrlead"],json={"grade":"X"})
    check("非法等级被拒 400", st==400, d.get("message"))

print("\n===== 汇总 =====")
print(f"PASS {len(OK)} / FAIL {len(FAIL)}")
for f in FAIL: print(" -", f)

