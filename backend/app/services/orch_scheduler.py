"""
M7 轻量调度器 - 接口契约 3.7 扩展

无需专业调度中间件（M7.5-附：引入专业调度中间件的运维成本远大于收益）。
提供三项能力：
  1. 失败任务自动重试：上限 3 次，间隔 1/5/15 分钟；数据不足不重试
  2. 超时任务扫描：服务重启或定时扫「执行中且超时」任务，标记 interrupted
  3. T3 季度定时：季度首日若无本季度 T3 任务，自动创建（服务账号权限）

调用方式：
  - 生产：由系统 cron 每分钟调用 run_scheduler()
  - 开发/测试：直接 python -m app.services.orch_scheduler
"""
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.permission_context import PermContext, load_perm_context
from app.db.session import SessionLocal
from app.models.orch_task import OrchTask
from app.models.sys_user import SysUser
from app.services.orch_service import (
    T1, T2, T3, TASK_NAMES, TIMEOUTS, OrchService,
)

# 系统服务账号：定时任务专用，只读，不写业务数据（M7.4-附）
SCHEDULER_USER_ID = 0  # 需在 sys_user 中有对应记录，或以 created_by=0 标记


def _scheduler_ctx(db: Session, user_id: int) -> PermContext:
    """为调度器构建只读 PermContext（权限 ≤ HR 负责人，M7.4-附）。

    兜底链：指定 user_id → admin 账号 → 任一 hr_lead → 报错。
    不能直接传 None 给 load_perm_context，那里会读 user.id。
    """
    user = None
    if user_id:
        user = db.query(SysUser).filter(SysUser.id == user_id).first()
    if user is None:
        user = db.query(SysUser).filter(SysUser.username == "admin").first()
    if user is None:
        # 无 admin 时退到第一个 HR 负责人，权限最窄且有据可查
        from app.models.sys_role import SysRole
        from app.models.sys_user_role import SysUserRole

        user = (
            db.query(SysUser)
            .join(SysUserRole, SysUserRole.user_id == SysUser.id)
            .join(SysRole, SysRole.id == SysUserRole.role_id)
            .filter(SysRole.code == "hr_lead")
            .first()
        )
    if user is None:
        raise RuntimeError("调度器缺少可用服务账号（需要 admin 或 hr_lead 账号）")
    return load_perm_context(db, user)


# ============================================================
# 1. 失败任务自动重试
# ============================================================
def retry_failed_tasks(db: Session) -> dict:
    """
    检查状态为 failed、已重试次数未达上限、且下次重试时间已到的任务，
    自动续跑。返回重试统计。
    """
    now = datetime.now()
    due = (
        db.query(OrchTask)
        .filter(
            OrchTask.status == "failed",
            OrchTask.retry_count < OrchTask.max_retries,
            OrchTask.next_retry_at.isnot(None),
            OrchTask.next_retry_at <= now,
        )
        .all()
    )

    retried = 0
    skipped = 0
    for task in due:
        ctx = _scheduler_ctx(db, task.created_by)
        svc = OrchService(db)
        try:
            # 先记一次自动重试（_mark_failed 用这个计数决定下次间隔）
            task.retry_count = (task.retry_count or 0) + 1
            task.next_retry_at = None
            db.commit()
            svc.resume_task(ctx, task.id)
            retried += 1
        except Exception:
            # 续跑失败不中断调度，记录后继续下一条
            skipped += 1
            continue

    return {"retried": retried, "skipped": skipped, "checked": len(due)}


# ============================================================
# 2. 超时任务扫描（服务重启或定时）
# ============================================================
def scan_timeout_tasks(db: Session) -> dict:
    """
    将状态为 running 且已超过 TYPE 对应超时时间的任务标记为 interrupted。
    服务重启时应先调用一次，再按需定时调用。
    """
    now = datetime.now()
    running = db.query(OrchTask).filter(OrchTask.status == "running").all()
    interrupted = 0
    for task in running:
        timeout = TIMEOUTS.get(task.type, 120)
        started = task.started_at or task.created_at
        if started and (now - started).total_seconds() > timeout:
            task.status = "interrupted"
            task.finished_at = now
            task.last_error = f"任务超时（>{timeout}s），服务重启或定时扫描标记"[:1024]
            db.commit()
            interrupted += 1
    return {"interrupted": interrupted, "checked": len(running)}


# ============================================================
# 3. T3 季度定时触发
# ============================================================
def _is_quarter_start(now: datetime) -> bool:
    """季度首日：1/4/7/10 月的 1 日。"""
    return now.day == 1 and now.month in (1, 4, 7, 10)


def _season_of(now: datetime) -> str:
    return f"{now.year}Q{(now.month - 1) // 3 + 1}"


def trigger_t3_quarterly(db: Session, created_by: int = SCHEDULER_USER_ID) -> dict:
    """
    若当前是季度首日，且本季度尚无 T3 任务（任何状态），则自动创建一个
    季度盘点任务（target_id=0 表示全公司）。返回是否创建。
    """
    now = datetime.now()
    if not _is_quarter_start(now):
        return {"created": False, "reason": "非季度首日", "season": _season_of(now)}

    season = _season_of(now)
    # MySQL 用 JSON_UNQUOTE(JSON_EXTRACT()) 取 JSON 字段；astext 是 PG 语法，会报错
    exists = (
        db.query(OrchTask)
        .filter(
            OrchTask.type == T3,
            func.json_unquote(func.json_extract(OrchTask.params, "$.season")) == season,
        )
        .first()
    )
    if exists:
        return {"created": False, "reason": f"{season} 已有 T3 任务", "season": season}

    ctx = _scheduler_ctx(db, created_by)
    svc = OrchService(db)
    task = svc.create_task(ctx, T3, 0, params={"season": season, "trigger": "scheduled"})
    return {"created": True, "season": season, "taskId": task["id"], "taskNo": task["taskNo"]}


# ============================================================
# 4. 统一入口
# ============================================================
# ============================================================
# 4. 简历解析任务回收（服务重启兜底）
# ============================================================
PARSE_STUCK_MINUTES = 10


def recover_stuck_parse_tasks(db: Session) -> dict:
    """把长时间停在 parsing 的解析任务标记为 failed。

    背景：导入解析走 FastAPI BackgroundTasks（进程内），服务重启或多 worker
    调度错位时任务会永久停在 parsing，批次进度永远不到 100%。
    策略：只标记失败、不自动重投（重投需要原文件与批次上下文），
    由前端「重试」按钮触发 POST /talent/parse/{task_id}/retry。
    """
    from app.models.talent_parse_task import TalentParseTask

    deadline = datetime.now() - timedelta(minutes=PARSE_STUCK_MINUTES)
    stuck = (
        db.query(TalentParseTask)
        .filter(
            TalentParseTask.status == "parsing",
            TalentParseTask.updated_at < deadline,
        )
        .limit(200)
        .all()
    )
    for task in stuck:
        task.status = "failed"
        task.reason_code = task.reason_code or "interrupted"
        task.error_msg = "解析中断（服务重启或进程退出），可重试"
    if stuck:
        db.flush()
    return {"scanned": len(stuck)}


LOG_RETENTION_DAYS = 365      # RTM R-005：操作日志留存 12 个月
LOG_PURGE_BATCH = 5000        # 单批删除上限，防止一次清出超大事务
_log_purge_last_date: Optional[str] = None  # 进程内每日一次的朴素守卫（幂等，重复跑无害）


def purge_expired_logs(db: Session, force: bool = False) -> dict:
    """清理超过 12 个月的操作日志（R-005 留存策略）。

    分批删除避免单事务过大；调度器每分钟跑一次，进程内按日期守卫，
    实际一天只清一次。force=True 供测试与手动触发。
    """
    global _log_purge_last_date
    today = datetime.now().strftime("%Y-%m-%d")
    if not force and _log_purge_last_date == today:
        return {"ran": False, "reason": "already_ran_today"}

    from app.models.sys_operation_log import SysOperationLog

    deadline = datetime.now() - timedelta(days=LOG_RETENTION_DAYS)
    total = 0
    while True:
        ids = [
            row[0]
            for row in db.query(SysOperationLog.id)
            .filter(SysOperationLog.created_at < deadline)
            .limit(LOG_PURGE_BATCH)
            .all()
        ]
        if not ids:
            break
        db.query(SysOperationLog).filter(SysOperationLog.id.in_(ids)).delete(
            synchronize_session=False
        )
        db.commit()
        total += len(ids)
        if len(ids) < LOG_PURGE_BATCH:
            break

    _log_purge_last_date = today
    return {"ran": True, "deleted": total, "before": deadline.isoformat()}


def run_scheduler(db: Optional[Session] = None) -> dict:
    """
    统一调度入口：依次执行 超时扫描 -> 失败重试 -> T3 定时 -> 导出任务 -> 解析任务回收。
    建议由系统 cron 每分钟调用一次。
    """
    own_session = False
    if db is None:
        db = SessionLocal()
        own_session = True
    try:
        timeout_result = scan_timeout_tasks(db)
        retry_result = retry_failed_tasks(db)
        t3_result = trigger_t3_quarterly(db)
        # 导出任务处理：M1.14-1.17 的异步生成环节
        from app.services.export_worker import process_pending_exports
        export_result = process_pending_exports(db)
        # 简历解析任务回收：进程内 BackgroundTasks 在服务重启后会丢失，
        # 卡在 parsing 的任务由这里兜底转为 failed（前端可一键重试）
        parse_recover = recover_stuck_parse_tasks(db)
        # 操作日志 12 个月留存清理（R-005）：每日一次，幂等
        log_purge = purge_expired_logs(db)
        db.commit()
        return {
            "ranAt": datetime.now().isoformat(),
            "timeout": timeout_result,
            "retry": retry_result,
            "t3": t3_result,
            "export": export_result,
            "parseRecover": parse_recover,
            "logPurge": log_purge,
        }
    finally:
        if own_session:
            db.close()


if __name__ == "__main__":
    # 直接运行：python -m app.services.orch_scheduler
    import json

    db = SessionLocal()
    try:
        result = run_scheduler(db)
        print(json.dumps(result, ensure_ascii=False, default=str, indent=2))
    finally:
        db.close()
