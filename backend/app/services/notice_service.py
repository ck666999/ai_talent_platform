"""
通知中心 - M8.4，接口契约 76 / 77

分层策略（M8.4 方案 A，目的是「别让 HR 三天后关掉全部通知」）：
    instant      失败任务 / 超 48h 复核 / 权限审批——量少且紧急，**不可关**
    daily_digest 每日一条摘要，含「数量变化 + 最需处理项及原因」，可关
    不提醒       知识库未命中（进待办按月聚合）、常规待办

与待办解耦：待办处理后消失，通知记录保留 30 天供回溯（M8.4-附）。
渠道可替换：本文件只写 inapp，channel 字段留口给二期企业微信/邮件，
调用方（todo/workbench）不感知渠道，将来只改本文件。

「每日 9 点」本期不引入调度器（M7.5 定的轻量调度还没上线）：
改为**首次进通知页时懒生成**当天摘要，幂等键 = 用户 + 类型 + 当天。
这样演示环境不依赖后台进程，也不会因缺调度而一整天没有摘要。
"""
from datetime import date, datetime, timedelta
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.permission_context import PermContext
from app.exceptions import AppException
from app.models.notification import Notification
from app.models.notification_setting import NotificationSetting
from app.models.todo_item import TodoItem

KEEP_DAYS = 30
DIGEST_TYPES = ("daily_digest",)
INSTANT_LOCKED = "失败任务与超时复核属于事故隐患，不允许关闭（M8.4-附）"


class NoticeService:
    def __init__(self, db: Session):
        self.db = db

    # ==========================================================
    # 76 列表
    # ==========================================================
    def list(
        self,
        ctx: PermContext,
        type_: Optional[str] = None,
        unread_only: bool = False,
        page: int = 1,
        page_size: int = 20,
        skip_generate: bool = False,
    ) -> dict:
        if not skip_generate:
            self.generate(ctx)

        since = datetime.now() - timedelta(days=KEEP_DAYS)
        q = self.db.query(Notification).filter(
            Notification.user_id == ctx.user_id,
            Notification.created_at >= since,
        )
        if type_:
            q = q.filter(Notification.type == type_)
        if unread_only:
            q = q.filter(Notification.read_at.is_(None))

        total = q.count()
        rows = (
            q.order_by(Notification.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
        return {
            "list": [
                {
                    "id": str(n.id),
                    "type": n.type,
                    "title": n.title,
                    "content": n.content,
                    "linkUrl": n.link_url,
                    "channel": n.channel,
                    "read": n.read_at is not None,
                    "createdAt": n.created_at.isoformat() + "+08:00" if n.created_at else None,
                }
                for n in rows
            ],
            "total": total,
            "page": page,
            "pageSize": page_size,
            "unread": self.unread_count(ctx),
            "keepDays": KEEP_DAYS,
        }

    def unread_count(self, ctx: PermContext) -> int:
        since = datetime.now() - timedelta(days=KEEP_DAYS)
        return (
            self.db.query(func.count(Notification.id))
            .filter(
                Notification.user_id == ctx.user_id,
                Notification.read_at.is_(None),
                Notification.created_at >= since,
            )
            .scalar()
        ) or 0

    def mark_read(self, ctx: PermContext, notice_id: Optional[int] = None) -> dict:
        q = self.db.query(Notification).filter(
            Notification.user_id == ctx.user_id, Notification.read_at.is_(None)
        )
        if notice_id is not None:
            q = q.filter(Notification.id == notice_id)
        n = q.update({Notification.read_at: datetime.now()}, synchronize_session=False)
        self.db.commit()
        return {"marked": n, "unread": self.unread_count(ctx)}

    # ==========================================================
    # 77 开关
    # ==========================================================
    def get_settings(self, ctx: PermContext) -> dict:
        rows = (
            self.db.query(NotificationSetting)
            .filter(NotificationSetting.user_id == ctx.user_id)
            .all()
        )
        digest = next((r.enabled for r in rows if r.type == "daily_digest"), True)
        return {
            # instant 恒为 True：不是「还没设置」，是设计上不允许关
            "instantEnabled": True,
            "dailyDigestEnabled": bool(digest),
            "instantLockedReason": INSTANT_LOCKED,
            "digestTime": "09:00",
            "keepDays": KEEP_DAYS,
        }

    def update_settings(self, ctx: PermContext, payload) -> dict:
        if payload.instantEnabled is False:
            raise AppException(status_code=400, detail=INSTANT_LOCKED, code="40001")

        if payload.dailyDigestEnabled is not None:
            row = (
                self.db.query(NotificationSetting)
                .filter(
                    NotificationSetting.user_id == ctx.user_id,
                    NotificationSetting.type == "daily_digest",
                )
                .first()
            )
            if row:
                row.enabled = bool(payload.dailyDigestEnabled)
            else:
                self.db.add(NotificationSetting(
                    user_id=ctx.user_id, type="daily_digest",
                    enabled=bool(payload.dailyDigestEnabled),
                ))
            self.db.commit()
        return self.get_settings(ctx)

    # ==========================================================
    # 生成（懒触发，幂等）
    # ==========================================================
    def generate(self, ctx: PermContext) -> dict:
        created = {
            "instant": self._generate_instant(ctx),
            "digest": self._generate_digest(ctx),
        }
        if created["instant"] or created["digest"]:
            self.db.commit()
        return created

    def _generate_instant(self, ctx: PermContext) -> int:
        """失败任务与超时复核：urgency=1 且未处理 → 即时通知。
        这两类不受开关控制（M8.4-附），因为关掉即事故隐患。"""
        todos = (
            self.db.query(TodoItem)
            .filter(
                TodoItem.handled_at.is_(None),
                TodoItem.urgency == 1,
            )
            .all()
        )
        todos = [t for t in todos if self._visible(ctx, t)]
        today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        n = 0
        for t in todos:
            link = f"/todos/{t.id}"
            exists = (
                self.db.query(Notification.id)
                .filter(
                    Notification.user_id == ctx.user_id,
                    Notification.type == "instant",
                    Notification.link_url == link,
                    Notification.created_at >= today_start,
                )
                .first()
            )
            if exists:
                continue
            self.db.add(Notification(
                user_id=ctx.user_id,
                type="instant",
                title=f"【需立即处理】{t.title}",
                content="该事项标记为紧急，请优先处理",
                link_url=link,
                channel="inapp",
            ))
            n += 1
        return n

    def _generate_digest(self, ctx: PermContext) -> int:
        """每日摘要：数量变化 + 最需处理项及原因（只报总数没有信息量，M8.4-附）"""
        if not self.get_settings(ctx)["dailyDigestEnabled"]:
            return 0

        today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        exists = (
            self.db.query(Notification.id)
            .filter(
                Notification.user_id == ctx.user_id,
                Notification.type == "daily_digest",
                Notification.created_at >= today_start,
            )
            .first()
        )
        if exists:
            return 0

        from app.services.todo_service import BUCKET_RANK, _bucket

        todos = (
            self.db.query(TodoItem)
            .filter(TodoItem.handled_at.is_(None))
            .all()
        )
        todos = [t for t in todos if self._visible(ctx, t)]
        if not todos:
            return 0

        now = datetime.now()
        buckets = {"overdue": 0, "today": 0, "thisWeek": 0, "later": 0}
        for t in todos:
            buckets[_bucket(t.due_at, now)] += 1

        # 数量变化：近 24h 新增未处理 - 近 24h 已处理，避免依赖「昨天的快照」
        yday = now - timedelta(hours=24)
        added = sum(1 for t in todos if t.created_at and t.created_at >= yday)
        handled = (
            self.db.query(func.count(TodoItem.id))
            .filter(TodoItem.handled_at.isnot(None), TodoItem.handled_at >= yday,
                    TodoItem.handled_by != 0)
            .scalar()
        ) or 0
        delta = added - handled

        first = sorted(todos, key=lambda t: (BUCKET_RANK[_bucket(t.due_at, now)], t.urgency))[0]
        reason = self._reason(first, now)

        sign = "+" if delta > 0 else ""
        title = f"今日待办 {len(todos)} 项（{sign}{delta}）：逾期 {buckets['overdue']}、今日 {buckets['today']}、本周 {buckets['thisWeek']}"
        content = f"最需处理：{first.title}。{reason}"

        self.db.add(Notification(
            user_id=ctx.user_id,
            type="daily_digest",
            title=title,
            content=content,
            link_url="/todos",
            channel="inapp",
        ))
        return 1

    def _reason(self, todo: TodoItem, now: datetime) -> str:
        if todo.due_at is None:
            return "无硬性时限，建议本周内处理"
        if todo.due_at < now:
            hours = int((now - todo.due_at).total_seconds() // 3600)
            if todo.source == "m5_exam":
                return f"已超 {hours} 小时，超过 48 小时将不计入评级统计（M5.2）"
            if todo.source == "m7_orch":
                return f"已失败 {hours} 小时，流水线阻塞"
            return f"已逾期 {hours} 小时"
        return f"将于 {todo.due_at.strftime('%m-%d %H:%M')} 到期"

    def _visible(self, ctx: PermContext, t: TodoItem) -> bool:
        """通知只发给「能处理的人」：按 todo 的行级范围判一次，
        否则员工会收到全公司待办摘要（这是最常见的越权泄露路径）"""
        if ctx.scope_type == "all":
            return True
        if ctx.scope_type == "dept":
            return t.dept_id in (ctx.dept_id, None)
        if ctx.profile_id is None:
            return t.dept_id is None and t.profile_id is None
        return t.profile_id == ctx.profile_id or (t.profile_id is None and t.dept_id is None)
