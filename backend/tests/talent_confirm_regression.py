"""
档案确认（方案 B）端到端回归

覆盖：
  1) 静态接线：三处阈值统一为 0.8、详情页确认区块、value=None 不清空字段
  2) 服务健康 / 登录 / 权限点
  3) 临时档案（不碰 146/147 演示数据）：pending_confirm + 低置信字段
  4) 逐项确认：只传 name → 状态推进 active，且字段值不被清空（数据保护）
  5) 全部确认：带改动值 + acceptAllAbove=0 → 新值落库、低置信清零
  6) 权限反例：biz_lead 无 talent:write → 403
  7) 只读扫描 _scan_confirm_field：阈值 0.8 后 146/147 会被扫出待办
  8) 前端 SPA 与 vite 代理链路

幂等：每次用唯一临时档案，结束即清理；不修改任何现有档案。
用法（backend 目录下）：PYTHONPATH=. python tests/talent_confirm_regression.py
"""
import json
import sys
import uuid
from pathlib import Path

import requests
from sqlalchemy import text

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))

from app.core.permission_context import PermContext  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models.talent_change_log import TalentChangeLog  # noqa: E402
from app.models.talent_profile import TalentProfile  # noqa: E402
from app.models.talent_tag_rel import TalentTagRel  # noqa: E402
from app.models.todo_item import TodoItem  # noqa: E402
from app.services.todo_service import LOW_CONF, TodoService  # noqa: E402

BASE = "http://127.0.0.1:8013/api/v1"
FRONT = "http://127.0.0.1:5173"
PASS: list[str] = []
FAIL: list[str] = []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + ((" | " + str(detail)) if detail else ""))


def login(username):
    r = requests.post(
        f"{BASE}/auth/login",
        json={"username": username, "password": "demo1234"},
        timeout=20,
    )
    assert r.status_code == 200, (username, r.status_code, r.text)
    d = r.json()["data"]
    return d["access_token"], d["user"]


def H(token):
    return {"Authorization": "Bearer " + token}


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def create_fixture(db) -> int:
    suffix = uuid.uuid4().hex[:8]
    p = TalentProfile(
        tenant_id=1,
        subject_type="candidate",
        status="pending_confirm",
        name=f"回归_档案确认_{suffix}",
        phone=f"1999{suffix[:7]}",
        email=f"reg_{suffix}@example.com",
        city="深圳",
        highest_edu="本科",
        major="计算机科学与技术",
        work_years=3,
        latest_company="回归测试原公司",
        latest_position="回归测试原岗位",
        has_work_exp=1,
        field_confidence={
            "name": 0.85, "phone": 0.95, "email": 0.95,
            "highest_edu": 0.9, "work_years": 0.85,
            "latest_company": 0.70, "latest_position": 0.75,
        },
        parse_confidence=0.8,
        data_completeness=0.8,
        created_by=1421,
        updated_by=1421,
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    return int(p.id)


def reset_fixture(db, pid: int) -> None:
    fc = {
        "name": 0.85, "phone": 0.95, "email": 0.95,
        "highest_edu": 0.9, "work_years": 0.85,
        "latest_company": 0.70, "latest_position": 0.75,
    }
    db.execute(
        text(
            "UPDATE talent_profile SET status='pending_confirm', field_confidence=:fc, "
            "latest_company=:c, latest_position=:p WHERE id=:pid"
        ),
        {"fc": json.dumps(fc), "c": "回归测试原公司", "p": "回归测试原岗位", "pid": pid},
    )
    db.commit()


def query_row(pid: int):
    """用全新 Session 复查落库结果。

    脚本主 Session 在创建临时档案后一直保持 REPEATABLE READ 快照，
    看不到后端服务（另一个进程）随后提交的数据；必须用新 Session 读取，
    否则会把「脚本没看到」误判成「功能没生效」。
    """
    with SessionLocal() as s:
        return s.execute(
            text(
                "SELECT status, latest_company, latest_position, field_confidence "
                "FROM talent_profile WHERE id=:pid"
            ),
            {"pid": pid},
        ).fetchone()


def cleanup(db, pid: int) -> None:
    for model in (TalentChangeLog, TalentTagRel, TodoItem):
        db.execute(
            text(f"DELETE FROM {model.__tablename__} WHERE profile_id = :pid"), {"pid": pid}
        )
    db.execute(text("DELETE FROM talent_profile WHERE id = :pid"), {"pid": pid})
    db.commit()


def main() -> int:
    print("=== 1) 静态接线 ===")
    detail = read(ROOT / "frontend/src/views/talent/detail.vue")
    todo_src = read(BACKEND / "app/services/todo_service.py")
    talent_src = read(BACKEND / "app/services/talent_service.py")
    import_src = read(BACKEND / "app/services/import_service.py")

    check("详情页阈值 CONF_THRESHOLD = 0.8", "const CONF_THRESHOLD = 0.8" in detail)
    check("详情页有档案确认区块", "档案确认" in detail and "conf-table" in detail)
    check("详情页有逐项确认 / 全部确认", "confirmOne" in detail and "confirmAll" in detail)
    check("全部确认使用 acceptAllAbove: 0", "acceptAllAbove: 0" in detail)
    check("详情页定义低置信字段中文映射", "CONF_FIELDS" in detail and "latest_company" in detail)
    check("todo_service LOW_CONF = 0.8", "LOW_CONF = 0.8" in todo_src, LOW_CONF)
    check("import_service 建档阈值 = 0.8", "LOW_CONFIDENCE_THRESHOLD = 0.8" in import_src)
    check("confirm_fields 不再把 value=None 写入档案", "item.value is not None" in talent_src)
    check("三处阈值一致", LOW_CONF == 0.8 and "LOW_CONFIDENCE_THRESHOLD = 0.8" in import_src)

    print("\n=== 2) 服务与登录 ===")
    r = requests.get("http://127.0.0.1:8013/health", timeout=10)
    check("/health 正常", r.status_code == 200 and r.json().get("status") == "ok", r.text[:80])
    hr, _ = login("hrlead")
    biz, _ = login("lihua")

    db = SessionLocal()
    pid = None
    try:
        print("\n=== 3) 临时档案 ===")
        pid = create_fixture(db)
        d = requests.get(f"{BASE}/talent/{pid}", headers=H(hr), timeout=20).json()["data"]
        check("详情状态 pending_confirm", d.get("status") == "pending_confirm", d.get("status"))
        fc = d.get("fieldConfidence") or {}
        check("详情含 0.70 / 0.75 低置信字段",
              fc.get("latest_company") == 0.7 and fc.get("latest_position") == 0.75, fc)
        check("详情回显当前值", d.get("work", {}).get("latestCompany") == "回归测试原公司",
              d.get("work", {}).get("latestCompany"))

        print("\n=== 4) 逐项确认（只传 name，不带 value） ===")
        r = requests.post(
            f"{BASE}/talent/{pid}/confirm", headers=H(hr),
            json={"fields": [{"name": "latest_company"}]}, timeout=30,
        )
        cd = r.json().get("data") or {}
        check("逐项确认返回 200", r.status_code == 200, r.text[:120])
        check("状态推进到 active", cd.get("status") == "active", cd.get("status"))
        row = query_row(pid)
        check("value=None 未清空当前公司（数据保护）", row[1] == "回归测试原公司", row[1])
        check("value=None 未清空当前职位", row[2] == "回归测试原岗位", row[2])
        fc2 = json.loads(row[3]) if isinstance(row[3], str) else (row[3] or {})
        check("被确认字段置信度置 1.0", float(fc2.get("latest_company", 0)) == 1.0,
              fc2.get("latest_company"))
        check("未确认字段保持原置信度", float(fc2.get("latest_position", 0)) == 0.75,
              fc2.get("latest_position"))
        check("响应返回剩余低置信数", cd.get("remainingLowConfidence") == 1,
              cd.get("remainingLowConfidence"))

        print("\n=== 5) 全部确认（改值 + acceptAllAbove=0） ===")
        reset_fixture(db, pid)
        r = requests.post(
            f"{BASE}/talent/{pid}/confirm", headers=H(hr),
            json={
                "fields": [
                    {"name": "latest_company", "value": "回归测试新公司"},
                    {"name": "latest_position"},
                ],
                "acceptAllAbove": 0,
            },
            timeout=30,
        )
        cd = r.json().get("data") or {}
        check("全部确认返回 200", r.status_code == 200, r.text[:120])
        check("状态 active", cd.get("status") == "active", cd.get("status"))
        check("剩余低置信数 = 0", cd.get("remainingLowConfidence") == 0,
              cd.get("remainingLowConfidence"))
        row = query_row(pid)
        check("改动值落库", row[1] == "回归测试新公司", row[1])
        check("未改动值保持原值", row[2] == "回归测试原岗位", row[2])
        fc3 = json.loads(row[3]) if isinstance(row[3], str) else (row[3] or {})
        check("所有字段置信度均为 1.0",
              all(float(v) == 1.0 for v in fc3.values()), fc3)

        print("\n=== 6) 权限反例 ===")
        r = requests.post(
            f"{BASE}/talent/{pid}/confirm", headers=H(biz),
            json={"fields": [{"name": "latest_company"}]}, timeout=20,
        )
        check("biz_lead 无 talent:write → 403", r.status_code == 403, r.status_code)

        print("\n=== 7) 只读扫描：阈值统一后 146/147 会被扫出待办 ===")
        ctx = PermContext(
            user_id=1421, username="hrlead", real_name="赵敏",
            roles=["hr_lead"], perms={"talent:read", "talent:write"}, scope_type="all",
        )
        drafts = TodoService(db)._scan_confirm_field(ctx)
        ids = {d.profile_id for d in drafts}
        check("_scan_confirm_field 命中 146 党喆", 146 in ids, sorted(ids)[:20])
        check("_scan_confirm_field 命中 147 陈康", 147 in ids, sorted(ids)[:20])
        check("扫描结果含低置信字段中文名",
              all("当前公司" in d.title or "当前职位" in d.title or "低置信字段" in d.title
                  for d in drafts if d.profile_id in (146, 147)),
              [d.title for d in drafts if d.profile_id in (146, 147)])

        print("\n=== 8) 前端链路 ===")
        r = requests.get(f"{FRONT}/talent/147", timeout=15)
        check("SPA /talent/147 可访问", r.status_code == 200, r.status_code)
        r = requests.get(f"{FRONT}/api/v1/talent/147", headers=H(hr), timeout=20)
        check("vite 代理详情接口 200", r.status_code == 200, r.status_code)

    finally:
        if pid is not None:
            cleanup(db, pid)
            print(f"\n临时档案 {pid} 已清理")
        db.close()

    print(f"\n=== 汇总: {len(PASS)} PASS / {len(FAIL)} FAIL ===")
    if FAIL:
        for f in FAIL:
            print("  FAILED:", f)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
