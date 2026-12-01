"""
导出任务处理器：扫描 sys_export_task 中 pending 的任务，生成 CSV 并落存储。

由 run_scheduler 每分钟调用（与 M7 调度器同循环）。任务流转：
    pending -> running → done        （生成成功）
    pending → running → failed      （生成失败，last_error 记录原因）

设计要点：
- 档案导出复用 PermContext 数据范围（admin/all 全量；dept 限本部门；self 拒绝批量导出）
- 字段范围以任务创建时的 field_scope 快照为准（权限变更不影响已提交任务）
- L3 字段在 field_scope 生成阶段已被排除（见 export_service._get_field_config）
"""
import csv
import io
import json
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.sys_export_task import SysExportTask
from app.models.talent_profile import TalentProfile
from app.models.sys_operation_log import SysOperationLog
from app.models.sys_user import SysUser
from app.core.permission_context import load_perm_context
from app.services import storage_service

MASK_PHONE = lambda p: (p[:3] + "****" + p[-4:]) if p and len(p) >= 7 else (p or "")


def process_pending_exports(db: Session) -> dict:
    """处理全部 pending 导出任务，返回本轮处理统计。"""
    # 0) 回收卡死的 running 任务（进程崩溃 / 重启导致）：超过 30 分钟未完成视为失败
    stale_deadline = datetime.now() - timedelta(minutes=30)
    stale = (
        db.query(SysExportTask)
        .filter(SysExportTask.status == "running", SysExportTask.created_at < stale_deadline)
        .all()
    )
    for s in stale:
        s.status = "failed"
        s.last_error = "导出中断（进程退出或超时），请重新提交"
        s.finished_at = datetime.now()
    if stale:
        db.commit()

    tasks = (
        db.query(SysExportTask)
        .filter(SysExportTask.status == "pending")
        .order_by(SysExportTask.id)
        .limit(20)  # 单轮上限，避免一次拖死调度循环
        .all()
    )
    done, failed = 0, 0
    for t in tasks:
        # 原子抢占（compare-and-set）：只有把 pending 改成 running 成功的进程才执行，
        # 多实例/多 worker 同时扫描时不会重复生成同一份 CSV。
        claimed = (
            db.query(SysExportTask)
            .filter(SysExportTask.id == t.id, SysExportTask.status == "pending")
            .update({"status": "running"}, synchronize_session=False)
        )
        db.commit()
        if not claimed:
            continue  # 被别的进程抢走了
        db.refresh(t)
        try:
            row_count = _generate(db, t)
            t.row_count = row_count
            t.status = "done"
            t.finished_at = datetime.now()
            done += 1
        except Exception as e:  # noqa: BLE001 单任务失败不影响其他任务
            t.status = "failed"
            t.last_error = str(e)[:500]
            failed += 1
        db.commit()
    return {"scanned": len(tasks), "done": done, "failed": failed, "staleRecovered": len(stale)}


# ---------- 生成器 ----------

def _generate(db: Session, task: SysExportTask) -> int:
    fields = task.field_scope or []
    qp = task.query_params or {}

    if task.export_type == "log":
        rows, header_map = _log_rows(db, fields, qp)
    elif task.export_type == "talent":
        rows, header_map = _talent_rows(db, task, fields, qp)
    else:
        raise ValueError(f"不支持的导出类型 {task.export_type}")

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([header_map[f] for f in fields if f in header_map])
    for r in rows:
        writer.writerow([r.get(f, "") for f in fields if f in header_map])

    data = b"\xef\xbb\xbf" + buf.getvalue().encode("utf-8")  # BOM 便于 Excel 打开
    now = datetime.now()
    rec = storage_service.save_upload(
        db,
        data,
        filename=f"{task.export_type}_export_{task.id}_{now:%Y%m%d%H%M%S}.csv",
        biz_type="report",
        uploaded_by=task.created_by,
    )
    db.commit()
    task.file_id = rec.id
    return len(rows)


def _talent_rows(db: Session, task: SysExportTask, fields: list, qp: dict):
    """档案导出：按创建人当时的权限范围取数。"""
    user = db.query(SysUser).get(task.created_by)
    ctx = load_perm_context(db, user)

    q = db.query(TalentProfile).filter(TalentProfile.deleted_at.is_(None))
    if not ctx.is_admin and ctx.scope_type != "all":
        if ctx.scope_type == "dept" and ctx.dept_id:
            q = q.filter(TalentProfile.dept_id == ctx.dept_id)
        else:
            q = q.filter(TalentProfile.id == -1)
    for k, col in (("subjectType", TalentProfile.subject_type), ("status", TalentProfile.status)):
        v = qp.get(k)
        if v:
            q = q.filter(col == v)
    kw = qp.get("keyword")
    if kw:
        like = f"%{kw}%"
        q = q.filter(
            TalentProfile.name.like(like)
            | TalentProfile.latest_company.like(like)
            | TalentProfile.latest_position.like(like)
        )

    rows = []
    for p in q.all():
        row = {
            "name": p.name,
            "city": p.city or "",
            "latest_company": p.latest_company or "",
            "latest_position": p.latest_position or "",
            "highest_edu": p.highest_edu or "",
            "major": p.major or "",
            "work_years": float(p.work_years) if p.work_years is not None else "",
            "expect_position": p.expect_position or "",
            "phone": p.phone or "",
            "email": p.email or "",
            "phone_masked": MASK_PHONE(p.phone),
        }
        rows.append(row)

    header_map = {
        "name": "姓名", "city": "城市", "latest_company": "当前公司",
        "latest_position": "当前职位", "highest_edu": "最高学历", "major": "专业",
        "work_years": "工作年限", "expect_position": "期望职位",
        "phone": "手机号", "email": "邮箱", "phone_masked": "手机号(脱敏)",
    }
    return rows, header_map


def _log_rows(db: Session, fields: list, qp: dict):
    """操作日志导出：固定审计字段。"""
    q = db.query(SysOperationLog)
    for k, col in (("module", SysOperationLog.module), ("action", SysOperationLog.action),
                   ("result", SysOperationLog.result)):
        v = qp.get(k)
        if v:
            q = q.filter(col == v)
    if qp.get("startAt"):
        q = q.filter(SysOperationLog.created_at >= qp["startAt"])
    if qp.get("endAt"):
        q = q.filter(SysOperationLog.created_at <= qp["endAt"])

    users = {u.id: u for u in db.query(SysUser).all()}
    rows = []
    for lg in q.order_by(SysOperationLog.created_at.desc()).all():
        u = users.get(lg.user_id)
        rows.append({
            "time": lg.created_at.isoformat() if lg.created_at else "",
            "user": (u.real_name if u else "") or str(lg.user_id or ""),
            "role": lg.user_role or "",
            "action": lg.action,
            "module": lg.module,
            "target": f"{lg.target_type}#{lg.target_id}" if lg.target_type else "",
            "result": lg.result,
            "ip": lg.ip or "",
        })

    header_map = {
        "time": "时间", "user": "操作人", "role": "角色", "action": "动作",
        "module": "模块", "target": "对象", "result": "结果", "ip": "IP",
    }
    return rows, header_map


if __name__ == "__main__":
    db = SessionLocal()
    try:
        print(json.dumps(process_pending_exports(db), ensure_ascii=False))
    finally:
        db.close()
