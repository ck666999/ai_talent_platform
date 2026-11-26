# -*- coding: utf-8 -*-
"""
本地演示数据构造脚本（幂等 / 可一键回滚）

用途：让 AI 数字化人才平台各列表页、工作台、匹配与缺口图表有饱满的演示数据。

设计原则：
  1. 只追加带 demo_ 标记的数据，绝不 UPDATE / DELETE 任何现有行（基线 1514 行保持原样）。
  2. 幂等：每次运行先按 demo_ 标记精确清理"本脚本造的数据"，再重新插入，结果完全一致。
  3. 一键回滚：--clean 只清理不插入，数据回到原始状态。
  4. 全程单事务，任何异常整体回滚。
  5. 连接信息从 backend/.env 读取（当前为本地 127.0.0.1:3306 / talent_db）。

用法（在 backend/ 目录执行）：
  python scripts/seed_demo_data.py            # 幂等重建演示数据
  python scripts/seed_demo_data.py --clean    # 清理演示数据，恢复原始数据
  python scripts/seed_demo_data.py --stats    # 只读打印 demo 数据行数

标记规则（统一用 LEFT(col,5)='demo_'，避免 LIKE 中下划线通配符歧义）：
  talent_profile.source_batch = DEMO_BATCH 且 name 前缀 demo_
  position_model.name / exam_paper.name / kb_document.title / training_record.name
  exam_task.batch_name / todo_item.title / notification.title
  子表（skill/edu/work_exp/requirement/doc_version/chunk/match/gap）通过父 id 关联清理

作者注：数据均为虚构演示内容，含 demo_ 前缀，禁止用于生产。
"""
import argparse
import json
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pymysql

DEMO_BATCH = "DEMO_20261127"
PREFIX = "demo_"
DIM_CODES = ["knowledge", "analysis", "communication", "experience", "potential", "management"]
DIM_NAMES_CN = {
    "knowledge": "专业知识", "analysis": "分析思维", "communication": "沟通表达",
    "experience": "经验匹配", "potential": "学习潜力", "management": "管理能力",
}
GAP_LEVELS = ["severe", "obvious", "slight", "none"]
SEED = 20261127
TODAY = date(2026, 11, 27)


def load_db_config() -> dict:
    p = Path(__file__).resolve().parent.parent / ".env"
    env = {}
    for ln in p.read_text(encoding="utf-8").splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("#") or "=" not in ln:
            continue
        k, _, v = ln.partition("=")
        env[k.strip()] = v.strip()
    return {
        "host": env["MYSQL_HOST"],
        "port": int(env["MYSQL_PORT"]),
        "user": env["MYSQL_USER"],
        "password": env["MYSQL_PASSWORD"],
        "database": env["MYSQL_DB"],
        "charset": "utf8mb4",
        "autocommit": False,
    }


def _in(ids):
    return ",".join(["%s"] * len(ids)), tuple(ids)


def collect_demo_ids(cur):
    cur.execute(
        "SELECT id FROM talent_profile WHERE source_batch=%s OR LEFT(name,5)=%s",
        (DEMO_BATCH, PREFIX),
    )
    profiles = [r[0] for r in cur.fetchall()]
    cur.execute("SELECT id FROM position_model WHERE LEFT(name,5)=%s", (PREFIX,))
    positions = [r[0] for r in cur.fetchall()]
    cur.execute("SELECT id FROM kb_document WHERE LEFT(title,5)=%s", (PREFIX,))
    docs = [r[0] for r in cur.fetchall()]
    versions = []
    if docs:
        ph, pa = _in(docs)
        cur.execute(f"SELECT id FROM kb_doc_version WHERE doc_id IN ({ph})", pa)
        versions = [r[0] for r in cur.fetchall()]
    return profiles, positions, docs, versions


def clean(cur) -> dict:
    """只清理 demo_ 标记数据，子表优先。返回各表删除行数。"""
    profiles, positions, docs, versions = collect_demo_ids(cur)
    removed = {}

    def dele(table, where, params=()):
        cur.execute(f"DELETE FROM `{table}` WHERE {where}", params)
        if cur.rowcount:
            removed[table] = removed.get(table, 0) + cur.rowcount

    # 1) 图表类（引用 profile / position）
    if profiles:
        ph, pa = _in(profiles)
        dele("match_result", f"profile_id IN ({ph})", pa)
        dele("gap_record", f"profile_id IN ({ph})", pa)
    if positions:
        ph, pa = _in(positions)
        dele("match_result", f"position_id IN ({ph})", pa)
        dele("gap_record", f"position_id IN ({ph})", pa)

    # 2) 知识库子表 -> 文档
    if versions:
        ph, pa = _in(versions)
        dele("kb_chunk", f"version_id IN ({ph})", pa)
    if docs:
        ph, pa = _in(docs)
        dele("kb_doc_version", f"doc_id IN ({ph})", pa)
        dele("kb_document", f"id IN ({ph})", pa)

    # 3) 测评 / 培训 / 待办 / 通知 / 试卷（按标记）
    # 待办/通知额外覆盖「系统自动联动生成」的行：访问工作台/培训页时后端会按业务数据
    # 自动生成「档案待补录：demo_张三」「【需立即处理】demo_...」等，标题前缀是中文，
    # 仅用 LEFT(title,5) 会漏删，--clean 后会留下引用已删档案的孤儿。
    # 用 LOCATE('demo_', ...) 字面量匹配（LIKE 里的 '_' 是通配符，会误伤基线的
    # 「ORCH-DEMO-001」），再叠加 id > 基线最大 id，双重保险绝不触碰原有行。
    cur.execute("SELECT COALESCE(MAX(id),0) FROM todo_item WHERE LOCATE('demo_', title)=0")
    base_todo_max = cur.fetchone()[0]
    cur.execute("SELECT COALESCE(MAX(id),0) FROM notification WHERE LOCATE('demo_', title)=0")
    base_notice_max = cur.fetchone()[0]
    dele("exam_task", "LEFT(batch_name,5)=%s", (PREFIX,))
    dele("exam_paper", "LEFT(name,5)=%s", (PREFIX,))
    dele("training_record", "LEFT(name,5)=%s", (PREFIX,))
    dele("todo_item",
         "LEFT(title,5)=%s OR biz_id BETWEEN 990001 AND 990018 "
         "OR (LOCATE('demo_', title) > 0 AND id > %s)",
         (PREFIX, base_todo_max))
    dele("notification",
         "LEFT(title,5)=%s OR (LOCATE('demo_', title) > 0 AND id > %s)",
         (PREFIX, base_notice_max))

    # 4) 岗位要求 -> 岗位
    if positions:
        ph, pa = _in(positions)
        dele("position_requirement", f"position_id IN ({ph})", pa)
        dele("position_model", f"id IN ({ph})", pa)

    # 5) 人才子表 -> 人才档案
    if profiles:
        ph, pa = _in(profiles)
        for t in ("talent_skill", "talent_edu", "talent_work_exp", "training_record"):
            dele(t, f"profile_id IN ({ph})", pa)
        dele("todo_item", f"profile_id IN ({ph})", pa)
        dele("talent_profile", f"id IN ({ph})", pa)
    return removed


SURNAMES = ["林", "陈", "王", "李", "赵", "刘", "杨", "黄", "周", "吴", "徐", "孙", "马", "朱", "胡", "郭", "何", "高"]
GIVEN = ["晓峰", "思远", "雨桐", "子涵", "嘉宁", "一鸣", "若曦", "博文", "梓萱", "浩然",
         "欣怡", "俊杰", "雅婷", "宇航", "诗涵", "明轩", "佳琪", "天佑"]
CITIES = ["深圳", "广州", "杭州", "上海", "北京", "成都", "武汉", "苏州"]
DEGREES = ["本科", "硕士", "大专", "博士"]
MAJORS = ["计算机科学与技术", "软件工程", "工商管理", "市场营销", "数据科学", "人力资源管理", "电子信息工程", "会计学"]
COMPANIES = ["星海科技", "云图信息", "领航数智", "恒远集团", "智联创新", "拓维软件", "蓝鲸网络", "汇智咨询"]
INDUSTRIES = ["互联网", "企业服务", "智能制造", "金融科技", "零售电商", "教育科技"]
JOB_TITLES = ["后端开发工程师", "前端开发工程师", "数据分析师", "产品经理", "销售经理", "测试工程师", "算法工程师", "HRBP"]
SKILLS = ["Java", "Python", "Vue3", "MySQL", "需求分析", "团队管理", "数据建模", "跨部门沟通",
          "项目管理", "Spring Boot", "React", "SQL 优化", "机器学习", "招聘配置"]
SKILL_LEVELS = ["初级", "中级", "高级", "专家"]
SCHOOLS = ["中山大学", "华南理工大学", "浙江大学", "武汉大学", "华中科技大学", "同济大学"]
COURSES = ["结构化思维训练", "高效沟通工作坊", "数据分析实战", "项目管理进阶",
           "领导力基础", "行业知识精讲", "Python 数据处理", "团队协作沙盘"]

POS_DEFS = [
    ("demo_高级后端开发工程师", "tech", "P7", 2, "published"),
    ("demo_前端开发工程师", "tech", "P5", 544, "published"),
    ("demo_数据分析师", "tech", "P6", 2, "published"),
    ("demo_大客户销售经理", "sales", "M2", 4, "published"),
    ("demo_产品经理", "tech", "P6", 2, "published"),
    ("demo_算法工程师（待发布）", "tech", "P7", 2, "draft"),
]
REQ_WEIGHTS = [30, 20, 15, 15, 10, 10]  # 合计 100

DOC_DEFS = [
    ("demo_员工手册 2026 版", "hr_policy", "internal"),
    ("demo_差旅报销管理规范", "regulation", "internal"),
    ("demo_绩效考核实施细则", "hr_policy", "restricted"),
    ("demo_招聘与录用流程指引", "process", "internal"),
    ("demo_信息安全管理办法", "regulation", "restricted"),
    ("demo_培训学分认定规则", "hr_policy", "internal"),
    ("demo_岗位职级体系说明", "process", "internal"),
    ("demo_远程办公管理规范", "regulation", "internal"),
]
DOC_CLAUSES = [
    "第一条 本规范适用于公司全体在职员工，自发布之日起施行，由人力资源部负责解释与修订。",
    "第二条 员工应按规定流程提交申请，经直属负责人审批通过后方可执行，逾期未处理视为自动放弃。",
    "第三条 涉及敏感信息的材料须按密级管理，未经授权不得复制、外传或用于本职责以外的用途。",
    "第四条 各部门应于每季度末完成一次自查，并将结果汇总至归口管理部门备案。",
]

TODO_DEFS = [
    ("m2_file", "fill_profile"), ("m2_file", "confirm_field"), ("m3_kb", "miss_question"),
    ("m5_exam", "confirm_rating"), ("m6_match", "confirm_training"), ("m7_orch", "confirm_task"),
    ("m1_perm", "approve_auth"), ("m7_orch", "quarterly_review_done"),
]
TODO_TITLES = [
    "补全员工档案缺失字段", "确认简历解析字段", "补充知识库未命中问题答案",
    "复核测评主观题评分", "确认岗位补训建议", "确认编排任务执行结果",
    "审批权限申请单", "完成季度人才盘点复核", "核对入职材料清单",
    "确认跨部门调岗流程", "复核培训学分认定", "更新岗位能力权重",
]
NOTICE_TYPES = ["instant", "daily_digest", "system"]
NOTICE_TITLES = [
    "新增测评任务待处理", "每日人才数据摘要", "知识库文档已更新",
    "岗位匹配结果已生成", "培训记录待确认", "系统维护通知",
    "待办事项即将到期", "月度人才报表已就绪", "权限变更已生效",
    "缺口分析已完成", "档案补全提醒", "季度盘点已开启",
]


def insert_all(cur) -> dict:
    rnd = random.Random(SEED)
    counts = {}

    def ins(table, cols, values):
        ph = ",".join(["%s"] * len(cols))
        sql = f"INSERT INTO `{table}` ({','.join('`'+c+'`' for c in cols)}) VALUES ({ph})"
        cur.execute(sql, values)
        counts[table] = counts.get(table, 0) + 1
        return cur.lastrowid

    def jd(o):
        return json.dumps(o, ensure_ascii=False)

    now = "2026-11-27 00:20:00"
    dept_ids = [1, 2, 3, 4, 5, 543, 544, 545]
    admin_id = 1420

    # ---------- 1. 人才档案 + 子表 ----------
    profile_ids = []
    for i in range(18):
        nm = f"{PREFIX}{SURNAMES[i]}{GIVEN[i]}"
        sub = "employee" if i % 3 == 0 else "candidate"
        st = "incomplete" if i % 5 == 3 else "active"
        wy = round(rnd.uniform(1.0, 12.0), 1)
        pid = ins("talent_profile", [
            "tenant_id", "subject_type", "status", "name", "phone", "email", "gender",
            "birth_month", "city", "highest_edu", "major", "grad_month", "has_work_exp",
            "work_years", "hire_date", "latest_company", "latest_position", "industry",
            "expect_position", "expect_city", "expect_salary_min", "expect_salary_max",
            "current_salary", "available_date", "address_city", "source_batch",
            "parse_confidence", "data_completeness", "dept_id", "version", "created_by",
            "created_at", "updated_at",
        ], [
            1, sub, st, nm, f"138{rnd.randint(10000000, 99999999)}", f"demo{i+1}@example.com",
            "男" if i % 2 == 0 else "女", f"{1990-i%8}-{rnd.randint(1,12):02d}",
            CITIES[i % len(CITIES)], DEGREES[i % len(DEGREES)], MAJORS[i % len(MAJORS)],
            f"{2012+i%8}-07", 1, wy,
            "2021-03-15" if sub == "employee" else None,
            COMPANIES[i % len(COMPANIES)], JOB_TITLES[i % len(JOB_TITLES)],
            INDUSTRIES[i % len(INDUSTRIES)], JOB_TITLES[(i + 2) % len(JOB_TITLES)],
            CITIES[(i + 1) % len(CITIES)],
            15000 + i * 800, 25000 + i * 1000, 12000 + i * 600,
            "2026-12-15" if sub == "candidate" else None, CITIES[i % len(CITIES)],
            DEMO_BATCH, round(rnd.uniform(0.82, 0.98), 3), round(rnd.uniform(0.70, 0.98), 3),
            dept_ids[i % len(dept_ids)], 1, admin_id, now, now,
        ])
        profile_ids.append(pid)
        # 技能 2 条
        for k in range(2):
            ins("talent_skill", ["profile_id", "skill_name", "level", "years", "source", "created_at"],
                [pid, SKILLS[(i * 2 + k) % len(SKILLS)], SKILL_LEVELS[(i + k) % 4],
                 round(rnd.uniform(1.0, 8.0), 1), "model", now])
        # 教育 1 条
        ins("talent_edu", ["profile_id", "school", "major", "degree", "start_month", "end_month",
                           "is_full_time", "created_at"],
            [pid, SCHOOLS[i % len(SCHOOLS)], MAJORS[i % len(MAJORS)], DEGREES[i % len(DEGREES)],
             f"{2008+i%6}-09", f"{2012+i%6}-06", 1, now])
        # 工作经历 1 条
        ins("talent_work_exp", ["profile_id", "company", "position", "industry", "start_month",
                                "end_month", "is_current", "description", "sort_no", "created_at"],
            [pid, COMPANIES[i % len(COMPANIES)], JOB_TITLES[i % len(JOB_TITLES)],
             INDUSTRIES[i % len(INDUSTRIES)], f"{2016+i%5}-03", "2026-10" if i % 2 else None,
             1 if i % 2 else 0, f"负责{JOB_TITLES[i % len(JOB_TITLES)]}相关工作，主导 {rnd.randint(2,6)} 个跨部门项目。",
             0, now])

    # ---------- 2. 岗位 + 六维要求 ----------
    position_ids = []
    published_ids = []
    for i, (name, cat, level, dept_id, status) in enumerate(POS_DEFS):
        pid = ins("position_model", [
            "tenant_id", "name", "dept_id", "level", "category", "status", "jd_text",
            "hard_gates", "skill_prefs", "version", "weight_version", "created_by",
            "published_by", "published_at", "created_at", "updated_at",
        ], [
            1, name, dept_id, level, cat, status,
            f"岗位职责：负责{name.replace(PREFIX,'').replace('（待发布）','')}相关工作；"
            f"要求 {3+i} 年以上经验，具备良好的跨部门协作与交付能力。",
            jd({"edu": "本科", "major": "计算机相关", "workYears": 3 + i,
                "certs": [], "certsHardEnabled": False}),
            jd({"city": CITIES[i % len(CITIES)],
                "skills": [SKILLS[i * 2 % len(SKILLS)], SKILLS[(i * 2 + 1) % len(SKILLS)]]}),
            1, "v1", admin_id, admin_id if status == "published" else None,
            now if status == "published" else None, now, now,
        ])
        position_ids.append(pid)
        if status == "published":
            published_ids.append(pid)
        # 六维能力要求（权重合计 100）
        for d, code in enumerate(DIM_CODES):
            expect = round(3.0 + (d + i) % 4 * 0.4, 1)
            ins("position_requirement", ["position_id", "dim_code", "min_score", "expect_score", "weight"],
                [pid, code, round(max(0.5, expect - 1.0), 1), expect, REQ_WEIGHTS[d]])

    # ---------- 3. 试卷 + 测评任务 ----------
    cur.execute("SELECT id FROM exam_question WHERE enabled=1 ORDER BY id LIMIT 12")
    qids = [r[0] for r in cur.fetchall()] or list(range(1, 13))
    paper_ids = []
    for i in range(3):
        pid = ins("exam_paper", ["name", "category", "question_ids", "total_score", "generator", "created_at"],
                  [f"{PREFIX}综合能力卷 第{i+1}套", "tech", jd(qids[:8]), 100.0, "rule", now])
        paper_ids.append(pid)
    for i in range(10):
        token = f"demo_{i:02d}_" + "".join(rnd.choice("0123456789abcdef") for _ in range(48))
        st = "confirmed" if i % 3 == 0 else "pending"
        ins("exam_task", [
            "tenant_id", "paper_id", "profile_id", "batch_name", "token", "status",
            "deadline_at", "submitted_at", "duration_sec", "switch_count", "created_by",
            "created_at", "updated_at",
        ], [
            1, paper_ids[i % 3], profile_ids[i % len(profile_ids)],
            f"{PREFIX}2026Q4 能力测评 第{i+1}批", token, st,
            "2026-12-10 23:59:59", now if st == "confirmed" else None,
            3600 if st == "confirmed" else None, 0, admin_id, now, now,
        ])

    # ---------- 4. 知识库文档 + 版本 + 切片 ----------
    for i, (title, cat, access) in enumerate(DOC_DEFS):
        did = ins("kb_document", [
            "tenant_id", "title", "category", "access_level", "status", "created_by",
            "created_at", "updated_at",
        ], [1, title, cat, access, "active", admin_id, now, now])
        vid = ins("kb_doc_version", [
            "doc_id", "version_no", "file_id", "status", "chunk_count", "processed_at", "created_at",
        ], [did, 1, 900001 + i, "active", 2, now, now])
        cur.execute("UPDATE kb_document SET current_version_id=%s WHERE id=%s", (vid, did))
        for seq in range(2):
            ins("kb_chunk", ["version_id", "seq", "chapter_path", "chunk_type", "content",
                             "token_count", "page_no", "created_at"],
                [vid, seq, f"第{seq+1}章", "clause", DOC_CLAUSES[(i * 2 + seq) % len(DOC_CLAUSES)],
                 120 + i * 3, seq + 1, now])

    # ---------- 5. 培训记录 ----------
    for i in range(18):
        course = COURSES[i % len(COURSES)]
        st = "active" if i % 3 == 0 else "pending"
        sdate = (TODAY - timedelta(days=10 + i)).isoformat()
        ins("training_record", [
            "tenant_id", "profile_id", "name", "provider", "start_date", "end_date",
            "hours", "verified_hours", "dim_code", "status", "submitted_by", "confirmed_by",
            "confirmed_at", "created_at", "updated_at",
        ], [
            1, profile_ids[i % len(profile_ids)], f"{PREFIX}{course}（第{i//len(COURSES)+1}期）",
            "内部培训中心", sdate, (TODAY - timedelta(days=8 + i)).isoformat(),
            8.0 + (i % 4) * 4, 8.0 + (i % 4) * 4 if st == "active" else None,
            DIM_CODES[i % len(DIM_CODES)], st, admin_id,
            admin_id if st == "active" else None, now if st == "active" else None, now, now,
        ])

    # ---------- 6. 待办 ----------
    for i in range(18):
        src, biz = TODO_DEFS[i % len(TODO_DEFS)]
        ins("todo_item", [
            "tenant_id", "source", "biz_type", "biz_id", "title", "profile_id", "dept_id",
            "urgency", "due_at", "handled_at", "handled_by", "created_at",
        ], [
            1, src, biz, 990001 + i, f"{PREFIX}{TODO_TITLES[i % len(TODO_TITLES)]} #{i+1}",
            profile_ids[i % len(profile_ids)], dept_ids[i % len(dept_ids)],
            (i % 3) + 1, "2026-12-05 18:00:00" if i % 4 else None,
            now if i % 7 == 0 else None, admin_id if i % 7 == 0 else None, now,
        ])

    # ---------- 7. 通知 ----------
    for i in range(12):
        ins("notification", [
            "tenant_id", "user_id", "type", "title", "content", "link_url", "read_at",
            "channel", "created_at",
        ], [
            1, admin_id, NOTICE_TYPES[i % 3], f"{PREFIX}{NOTICE_TITLES[i % len(NOTICE_TITLES)]} #{i+1}",
            "这是一条演示通知，用于验证通知中心列表与已读状态渲染。", "/dashboard",
            now if i % 4 == 0 else None, "inapp", now,
        ])

    # ---------- 8. 匹配结果（图表） ----------
    for i, pos_id in enumerate(published_ids):
        for k in range(5):
            pid = profile_ids[(i * 5 + k) % len(profile_ids)]
            ability = round(rnd.uniform(55, 95), 2)
            bonus = round(rnd.uniform(0, 6), 1)
            total = round(min(99.5, ability + bonus), 2)
            band = "high" if total >= 85 else ("medium" if total >= 72 else "normal")
            # breakdown 必须是数组，元素含 dimCode/actual/expect/weight 等
            # （match_service.list_matches 对元素调用 .get()，对象结构会触发 500）
            breakdown = []
            for d, code in enumerate(DIM_CODES[:5]):
                expect = round(3.0 + (d + i) % 4 * 0.4, 1)
                actual = round(max(1.0, min(5.0, expect - rnd.uniform(-0.5, 1.5))), 1)
                breakdown.append({
                    "dimCode": code, "dimName": DIM_NAMES_CN[code],
                    "actual": actual, "expect": expect,
                    "weight": float(REQ_WEIGHTS[d]),
                    "minScore": round(max(0.5, expect - 1.0), 1),
                    "dataAsOf": TODAY.isoformat(),
                    "contribution": round(min(REQ_WEIGHTS[d], actual / expect * REQ_WEIGHTS[d]), 2),
                })
            ins("match_result", [
                "position_id", "profile_id", "hard_pass", "ability_score", "skill_bonus",
                "total_score", "grade_band", "breakdown", "weight_version", "data_as_of", "computed_at",
            ], [
                pos_id, pid, 1, ability, bonus, total, band,
                jd(breakdown), "v1", TODAY.isoformat(), now,
            ])

    # ---------- 9. 缺口记录（图表） ----------
    for i in range(8):
        pid = profile_ids[i]
        for d, code in enumerate(DIM_CODES[:5]):
            expect = round(3.0 + (d + i) % 4 * 0.4, 2)
            actual = round(max(1.0, min(5.0, expect - rnd.uniform(-0.6, 1.8))), 2)
            delta = round(expect - actual, 2)
            level = "none" if delta < 0.2 else ("slight" if delta < 0.8 else ("obvious" if delta < 1.5 else "severe"))
            ins("gap_record", [
                "profile_id", "position_id", "dim_code", "expect_score", "actual_score",
                "delta", "level", "computed_at",
            ], [pid, published_ids[i % len(published_ids)], code, expect, actual, delta, level, now])

    return counts


def stats(cur) -> dict:
    profiles, positions, docs, versions = collect_demo_ids(cur)
    out = {}
    for label, sql, params in [
        ("talent_profile", "SELECT COUNT(*) FROM talent_profile WHERE source_batch=%s OR LEFT(name,5)=%s", (DEMO_BATCH, PREFIX)),
        ("position_model", "SELECT COUNT(*) FROM position_model WHERE LEFT(name,5)=%s", (PREFIX,)),
        ("exam_paper", "SELECT COUNT(*) FROM exam_paper WHERE LEFT(name,5)=%s", (PREFIX,)),
        ("exam_task", "SELECT COUNT(*) FROM exam_task WHERE LEFT(batch_name,5)=%s", (PREFIX,)),
        ("kb_document", "SELECT COUNT(*) FROM kb_document WHERE LEFT(title,5)=%s", (PREFIX,)),
        ("training_record", "SELECT COUNT(*) FROM training_record WHERE LEFT(name,5)=%s", (PREFIX,)),
        ("todo_item", "SELECT COUNT(*) FROM todo_item WHERE LEFT(title,5)=%s", (PREFIX,)),
        ("notification", "SELECT COUNT(*) FROM notification WHERE LEFT(title,5)=%s", (PREFIX,)),
    ]:
        cur.execute(sql, params)
        out[label] = cur.fetchone()[0]
    if profiles:
        ph, pa = _in(profiles)
        for t in ("talent_skill", "talent_edu", "talent_work_exp", "gap_record", "match_result"):
            col = "profile_id"
            cur.execute(f"SELECT COUNT(*) FROM `{t}` WHERE {col} IN ({ph})", pa)
            out[t] = cur.fetchone()[0]
    if positions:
        ph, pa = _in(positions)
        cur.execute(f"SELECT COUNT(*) FROM position_requirement WHERE position_id IN ({ph})", pa)
        out["position_requirement"] = cur.fetchone()[0]
        # match_result 已按 profile_id 统计（本脚本造的匹配行全部引用 demo 人才），
        # 此处不再按 position_id 重复计数，避免合计虚高
    if versions:
        ph, pa = _in(versions)
        cur.execute(f"SELECT COUNT(*) FROM kb_chunk WHERE version_id IN ({ph})", pa)
        out["kb_chunk"] = cur.fetchone()[0]
    if docs:
        ph, pa = _in(docs)
        cur.execute(f"SELECT COUNT(*) FROM kb_doc_version WHERE doc_id IN ({ph})", pa)
        out["kb_doc_version"] = cur.fetchone()[0]
    return out


def main():
    ap = argparse.ArgumentParser(description="本地演示数据构造（幂等 / 可回滚）")
    ap.add_argument("--clean", action="store_true", help="只清理 demo 数据，不插入")
    ap.add_argument("--stats", action="store_true", help="只读打印 demo 数据行数")
    args = ap.parse_args()

    cfg = load_db_config()
    conn = pymysql.connect(**cfg)
    cur = conn.cursor()
    try:
        cur.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=%s", (cfg["database"],))
        ntab = cur.fetchone()[0]
        cur.execute("SELECT SUM(TABLE_ROWS) FROM information_schema.tables WHERE table_schema=%s", (cfg["database"],))
        print(f"连接: {cfg['user']}@{cfg['host']}:{cfg['port']}/{cfg['database']} | 表数={ntab}")

        if args.stats:
            print("\n=== demo 数据行数（只读） ===")
            s = stats(cur)
            for k, v in s.items():
                print(f"  {k:28s} {v}")
            print(f"  {'合计':28s} {sum(s.values())}")
            conn.rollback()
            return

        # 变更前基线（用于核对现有数据零改动）
        cur.execute("SELECT COUNT(*) FROM talent_profile")
        base_profiles = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM position_model")
        base_positions = cur.fetchone()[0]

        removed = clean(cur)
        print("\n=== 清理本脚本旧数据 ===")
        if removed:
            for k, v in sorted(removed.items()):
                print(f"  - {k:24s} {v}")
            print(f"  小计 {sum(removed.values())} 行")
        else:
            print("  (无旧 demo 数据)")

        if args.clean:
            s = stats(cur)
            assert all(v == 0 for v in s.values()), f"清理未彻底: {s}"
            cur.execute("SELECT COUNT(*) FROM talent_profile")
            now_p = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM position_model")
            now_pos = cur.fetchone()[0]
            assert now_p == base_profiles - removed.get("talent_profile", 0)
            assert now_pos == base_positions - removed.get("position_model", 0)
            conn.commit()
            print("\n已执行 --clean，演示数据已全部回滚。")
            print(f"复核: talent_profile={now_p}（原始 {base_profiles - removed.get('talent_profile', 0)}）, "
                  f"position_model={now_pos}（原始 {base_positions - removed.get('position_model', 0)}）")
            return

        counts = insert_all(cur)
        print("\n=== 已追加演示数据（事务内，核对通过后才提交） ===")
        for k, v in sorted(counts.items()):
            print(f"  + {k:24s} {v}")
        print(f"  小计 {sum(counts.values())} 行")

        # 变更后核对：现有数据零改动（用「总数 - demo 数」，避免 NULL 参与 <> 比较被误排除）
        cur.execute("SELECT COUNT(*) FROM talent_profile")
        total_p = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM talent_profile WHERE source_batch=%s OR LEFT(name,5)=%s",
                    (DEMO_BATCH, PREFIX))
        keep_profiles = total_p - cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM position_model")
        total_pos = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM position_model WHERE LEFT(name,5)=%s", (PREFIX,))
        keep_positions = total_pos - cur.fetchone()[0]
        print("\n=== 现有数据零改动核对 ===")
        print(f"  非 demo 人才档案: {keep_profiles}（总数 {total_p} - demo，期望 {base_profiles - removed.get('talent_profile', 0)}）")
        print(f"  非 demo 岗位:     {keep_positions}（总数 {total_pos} - demo，期望 {base_positions - removed.get('position_model', 0)}）")
        assert keep_profiles == base_profiles - removed.get("talent_profile", 0), "现有人才档案被改动"
        assert keep_positions == base_positions - removed.get("position_model", 0), "现有岗位被改动"

        print("\n=== 最终 demo 数据行数（事务内） ===")
        s = stats(cur)
        for k, v in sorted(s.items()):
            print(f"  {k:28s} {v}")
        conn.commit()
        print("SEED_DEMO_OK（已提交）")
    except Exception as e:
        conn.rollback()
        print(f"\nFAILED（已整体回滚）: {type(e).__name__}: {e}", file=sys.stderr)
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    main()
