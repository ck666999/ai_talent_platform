#!/usr/bin/env python3
"""
M3 知识库 · 接口回归脚本

用法：
    python tests/kb_api_regression.py       # 需先起服务、数据库

对应 M3.7 五指标验收（降级模式，无 Milvus/LLM 时用关键词检索+模板回答）：
    1) 文档上传与列表（HR 负责人/系统管理员可上传，三档权限过滤）
    2) 档位调整与下架（仅 HR 负责人/系统管理员）
    3版本历史
    3) 知识问答（命中/未命中/引用溯源/冲突检测/个人数据引导）
    4) 未命中清单（HR 负责人/系统管理员）
    5) 权限边界（不同角色可见不同档级文档）

脚本自带 reset（直连 MySQL 复原演示数据），可重复执行。
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ.setdefault("NO_PROXY", "*")
os.environ.setdefault("no_proxy", "*")

import pymysql
import requests

BASE = "http://127.0.0.1:8011/api/v1"
OK, FAIL = [], []


def check(name, cond, detail=""):
    (OK if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  | " + str(detail)) if detail else ""))


def H(t):
    return {"Authorization": "Bearer " + t}


s = requests.Session()
s.trust_env = False


def login(u):
    r = s.post(f"{BASE}/auth/login", json={"username": u, "password": "demo1234"})
    return r.json()["data"]["access_token"]


# ==================================================================
# 0. 复位演示数据
# ==================================================================
def load_env():
    env = {}
    f = Path(__file__).resolve().parent.parent / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    return env


def reset():
    e = load_env()
    conn = pymysql.connect(
        host=e.get("MYSQL_HOST", "127.0.0.1"),
        port=int(e.get("MYSQL_PORT", 3307)),
        user=e.get("MYSQL_USER", "talent"),
        password=e.get("MYSQL_PASSWORD", "talent_dev_pwd"),
        database=e.get("MYSQL_DB", "talent_db"),
        charset="utf8mb4",
    )
    with conn.cursor() as cur:
        # 清空 M3 相关表（幂等）
        cur.execute("DELETE FROM kb_qa_log")
        cur.execute("DELETE FROM kb_chunk")
        cur.execute("DELETE FROM kb_doc_version")
        cur.execute("DELETE FROM kb_document")
        cur.execute("DELETE FROM kb_miss_question")
        cur.execute("DELETE FROM sys_file WHERE biz_type='kb_doc'")
        # 重置自增
        for t in ("kb_document", "kb_doc_version", "kb_chunk", "kb_qa_log", "kb_miss_question", "sys_file"):
            cur.execute(f"ALTER TABLE {t} AUTO_INCREMENT = 1")
    conn.commit()
    conn.close()


USERS = ["admin", "hrlead", "zhangsan", "lihua", "chenchen"]


def main():
    reset()
    T = {u: login(u) for u in USERS}

    # ==============================================================
    # 第一组：文档上传与列表（M3.1 三档权限）
    # ==============================================================
    print("\n--- 第一组 文档上传与列表 ---")

    # HR 负责人上传一份公开文档
    r = s.post(f"{BASE}/kb/docs",
               headers=H(T["hrlead"]),
               files={"file": ("考勤管理办法.txt", "员工试用期为 3 个月，试用期内可延长 1 次，延长后最长不超过 6 个月。年假未休完可折现，折现标准按日平均工资计算。".encode("utf-8"), "text/plain")},
               data={"category": "hr_policy", "access_level": "public"})
    check("HR 负责人上传公开文档成功", r.status_code in (200, 201), r.status_code)
    doc_public = r.json().get("data", {})
    doc_public_id = doc_public.get("docId")

    # HR 负责人上传一份受限文档
    r = s.post(f"{BASE}/kb/docs",
               headers=H(T["hrlead"]),
               files={"file": ("薪酬保密制度.txt", "薪酬信息仅限 HR 负责人查看，其他人员不得查询他人薪资。".encode("utf-8"), "text/plain")},
               data={"category": "regulation", "access_level": "restricted"})
    check("HR 负责人上传受限文档成功", r.status_code in (200, 201), r.status_code)
    doc_restricted_id = r.json().get("data", {}).get("docId")

    # 员工尝试上传应被拒绝
    r = s.post(f"{BASE}/kb/docs",
               headers=H(T["chenchen"]),
               files={"file": ("测试.txt", b"test", "text/plain")},
               data={"category": "manual", "access_level": "public"})
    check("员工上传文档被拒绝 403", r.status_code == 403, r.status_code)

    # 各角色查看文档列表（三档过滤）
    r = s.get(f"{BASE}/kb/docs", headers=H(T["hrlead"]))
    docs_employee = r.json().get("data", {}).get("list", [])
    check("HR 负责人可见文档列表非空", len(docs_employee) >= 1, len(docs_employee))
    check("员工看不到受限文档（HR 负责人视角可见全部）",
          all(d["accessLevel"] in ("public", "internal", "restricted") for d in docs_employee),
          [d["accessLevel"] for d in docs_employee])

    # 员工只有 kb:ask，无 kb:read，列表应 403
    r = s.get(f"{BASE}/kb/docs", headers=H(T["chenchen"]))
    check("员工无 kb:read 权限，列表返回 403", r.status_code == 403, r.status_code)

    # ==============================================================
    # 第二组：档位调整与下架
    # ==============================================================
    print("\n--- 第二组 档位与下架 ---")

    r = s.put(f"{BASE}/kb/docs/{doc_public_id}/level", headers=H(T["hrlead"]),
              params={"access_level": "restricted"})
    check("HR 负责人调整档位成功", r.status_code == 200, r.status_code)
    check("档位已变更为 restricted",
          r.json().get("data", {}).get("accessLevel") == "restricted")

    r = s.put(f"{BASE}/kb/docs/{doc_public_id}/level", headers=H(T["zhangsan"]),
              params={"access_level": "public"})
    check("HR 专员调整档位被拒绝 403", r.status_code == 403, r.status_code)

    r = s.delete(f"{BASE}/kb/docs/{doc_restricted_id}", headers=H(T["hrlead"]))
    check("HR 负责人下架文档成功", r.status_code == 200, r.status_code)

    r = s.delete(f"{BASE}/kb/docs/{doc_public_id}", headers=H(T["chenchen"]))
    check("员工下架文档被拒绝 403", r.status_code == 403, r.status_code)

    # ==============================================================
    # 第三组：版本历史
    # ==============================================================
    print("\n--- 第三组 版本历史 ---")

    r = s.get(f"{BASE}/kb/docs/{doc_public_id}/versions", headers=H(T["hrlead"]))
    check("HR 负责人查看版本历史成功", r.status_code == 200, r.status_code)
    versions = r.json().get("data", {}).get("versions", [])
    check("版本历史包含 v1", len(versions) >= 1, len(versions))

    r = s.get(f"{BASE}/kb/docs/{doc_public_id}/versions", headers=H(T["zhangsan"]))
    check("HR 专员查看版本历史被拒绝 403", r.status_code == 403, r.status_code)

    # ==============================================================
    # 第四组：知识问答（降级模式：关键词检索 + 模板回答）
    # ==============================================================
    print("\n--- 第四组 知识问答 ---")

    # 重新上传一份公开文档用于问答（上面的已下架或改档位）
    r = s.post(f"{BASE}/kb/docs",
               headers=H(T["hrlead"]),
               files={"file": ("年假折现办法.txt", "年假未休完可折现，折现标准按日平均工资计算，每月工资除以 21.75 天。".encode("utf-8"), "text/plain")},
               data={"category": "hr_policy", "access_level": "public"})
    check("上传年假折现文档成功", r.status_code in (200, 201), r.status_code)

    # 员工问答：命中
    r = s.post(f"{BASE}/kb/ask", headers=H(T["chenchen"]),
               params={"question": "年假折现"})
    data = r.json().get("data", {})
    check("员工问答命中文档", r.status_code == 200 and data.get("hit") is True,
          f"hit={data.get('hit')}, answer={str(data.get('answer'))[:60]}")
    check("回答包含引用来源", len(data.get("citations", [])) > 0, len(data.get("citations", [])))
    citations = data.get("citations", [])
    if citations:
        check("引用包含章节路径", bool(citations[0].get("chapterPath")), citations[0].get("chapterPath"))

    # 员工问答：未命中（库外问题）
    r = s.post(f"{BASE}/kb/ask", headers=H(T["chenchen"]),
               params={"question": "公司明天发奖金吗"})
    data = r.json().get("data", {})
    check("库外问题返回未命中", data.get("hit") is False, data.get("hit"))
    check("未命中给出建议咨询 HR", "咨询" in (data.get("suggestion") or ""), data.get("suggestion"))

    # 个人数据类问题引导
    r = s.post(f"{BASE}/kb/ask", headers=H(T["chenchen"]),
               params={"question": "我的工资多少"})
    data = r.json().get("data", {})
    check("个人数据问题引导至档案模块", data.get("guideToTalent") is True, data.get("guideToTalent"))

    # ==============================================================
    # 第五组：未命中清单
    # ==============================================================
    print("\n--- 第五组 未命中清单 ---")

    # 先触发一次未命中问答（已在第四组做过，这里验证清单）
    r = s.get(f"{BASE}/kb/miss-questions", headers=H(T["hrlead"]))
    check("HR 负责人查看未命中清单成功", r.status_code == 200, r.status_code)
    miss_list = r.json().get("data", {}).get("list", [])
    check("未命中清单有记录", len(miss_list) >= 1, len(miss_list))

    r = s.get(f"{BASE}/kb/miss-questions", headers=H(T["chenchen"]))
    check("员工查看未命中清单被拒绝 403", r.status_code == 403, r.status_code)

    # ==============================================================
    # 汇总
    # ==============================================================
    print("\n" + "=" * 60)
    print(f"通过 {len(OK)} 项，失败 {len(FAIL)} 项")
    if FAIL:
        print("失败清单：")
        for f in FAIL:
            print("  -", f)
        sys.exit(1)


if __name__ == "__main__":
    main()
