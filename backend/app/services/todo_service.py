"""
统一待办池 - M8.2，接口契约 73 / 74

设计（决策依据见 M8 需求基线确认单）：
    1. **一张表**：所有模块待办落 todo_item，UNIQUE(source,biz_type,biz_id) 防重复。
       各模块不需要在写入路径里关心待办，避免「新增一个入口就漏一处」。
    2. **惰性同步**：每次查列表先跑一次 sync（幂等 upsert + 收敛失效项）。
       好处是不改 M1/M2/M5/M6/M7 的写入代码就能持续产出待办；
       代价是读放大，故仅同步「当前用户可见范围」，不做全库扫描。
       生产量级上来后换成事件驱动（写业务数据时发消息），本文件的扫描器可原地复用。
    3. **逾期规则按来源**（M8.2-附），落库时把 due_at 算好，查询只比时间：
         m2_file  超 24 小时      m5_exam  超 48 小时（M5.2：超 48h 不进评级统计）
         m7_orch  失败立即标红     m3_kb    按月聚合，不设逾期
         m6_match 不设硬性逾期
    4. **就地操作**：简单待办在卡片内直接处理；复杂待办返回 jumpUrl。
    5. **行级过滤在 SQL 层**：dept/profile 条件进 where，不靠接口参数。

未接入的来源（如实标注，不造数据）：
    - m2_file/duplicate：M2 查重是「检测即决策」（talent_duplicate_log 落库时已带结果），
      不存在「待处理」状态，故无待办。疑似重复在 M2 查重页处理。
    - （2026-11-24 更新）m1_perm 已接入：auth_application 审批流落地后，
      pending 申请单派生 approve_auth 待办，原「未接入」提示移除。
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import and_, false, func, or_
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.orm import Session

from app.core.permission_context import PermContext, apply_scope
from app.exceptions import AppException
from app.models.exam_rating import ExamRating
from app.models.exam_task import ExamTask
from app.models.auth_application import AuthApplication
from app.models.sys_role import SysRole
from app.models.sys_user import SysUser
from app.models.kb_miss_question import KbMissQuestion
from app.models.orch_task import OrchTask
from app.models.position_model import PositionModel
from app.models.sys_dept import SysDept
from app.models.sys_operation_log import SysOperationLog
from app.models.talent_profile import TalentProfile
from app.models.todo_item import TodoItem
from app.models.training_record import TrainingRecord

# 低置信阈值：必须与建档阈值 import_service.LOW_CONFIDENCE_THRESHOLD(0.8) 保持一致。
# 历史上这里是 0.7，导致置信度落在 [0.7, 0.8) 的档案被建档判为 pending_confirm，
# 却既不生成待办、详情页也不显示确认入口，永久卡在「待确认」（方案 B 修复）。
LOW_CONF = 0.8
# 单次同步上限，防止异常数据把一次请求拖成全表扫描
SCAN_LIMIT = 500

# GA-1：内部标识符 → 业务语言（标题对用户可见，不出现英文字段名/节点键）；
# 原始标识符经序列化 rawRef 透出，前端以悬浮 chip 保留可追溯性
# 与前端 detail.vue 的 CONF_FIELDS 保持同一套中文名
FIELD_LABELS = {
    "name": "姓名", "city": "城市", "latest_company": "当前公司",
    "latest_position": "当前职位", "highest_edu": "最高学历", "major": "专业",
    "work_years": "工作年限", "expect_position": "期望岗位", "birth_month": "出生年月",
    "phone": "手机号", "email": "邮箱", "gender": "性别",
    "grad_month": "毕业月份", "industry": "行业", "expect_city": "期望城市",
    "expect_salary_min": "期望薪资下限", "expect_salary_max": "期望薪资上限",
    "available_date": "到岗时间", "address_city": "住址城市",
    "address_district": "住址区县", "current_salary": "当前薪资",
}


def _field_label(k: str) -> str:
    return FIELD_LABELS.get(k, k)


def _node_label(task: OrchTask) -> str:
    """编排失败节点键 → 展示名（定义在 orch_service.NODE_DEFS；惰性导入避免环）。
    generate_package 等历史节点键已不在当前 NODE_DEFS 中（seed/旧版本遗留），
    用 EXTRA_NODE_LABELS 兜底，避免英文名直接暴露给用户。"""
    if not task.failed_node:
        return "未知"
    from app.services.orch_service import NODE_DEFS
    for _type, nodes in NODE_DEFS.items():
        for key, disp, _seq in nodes:
            if key == task.failed_node:
                return disp
    return EXTRA_NODE_LABELS.get(task.failed_node, task.failed_node)


EXTRA_NODE_LABELS = {
    "generate_package": "生成结果包",
    "resume": "简历解析",
    "package_list": "生成入职包清单",
}


def _task_type_label(task: OrchTask) -> str:
    """编排任务类型枚举 → 中文（onboarding_package → 新员工入职包）"""
    from app.services.orch_service import TASK_NAMES
    return TASK_NAMES.get(task.type, task.type)

SOURCE_NAMES = {
    "m1_perm": "权限审批",
    "m2_file": "人才档案",
    "m3_kb": "知识库",
    "m5_exam": "智能测评",
    "m6_match": "岗位匹配与培训",
    "m7_orch": "智能编排",
}

# (source, bizType, 所需权限点, 是否支持就地操作, 跳转路径模板, 是否本人专属)
BIZ_DEFS = [
    ("m2_file", "fill_profile", "talent:read", False, "/talent/{profileId}", False),
    # 低置信字段确认：员工也要能确认「自己那份」（M8.1 员工首页有「档案更新确认」）。
    # 用 talent:read 而非 talent:write，是因为给 employee 放开 talent:write 会连带
    # 打开查重/改档案等其他写接口；本人限制改在 handle() 里单独判一次，风险面最小。
    ("m2_file", "confirm_field", "talent:read", True, "/talent/{profileId}", False),
    ("m3_kb", "miss_question", "kb:read", False, "/kb/miss", False),
    ("m5_exam", "review_subjective", "exam:review", False, "/exam/reviews", False),
    ("m5_exam", "confirm_rating", "exam:rating", True, "/exam/ratings", False),
    # 本人专属：HR 的 scope=all 会覆盖全公司，但「我要去答题」不是 HR 的待办
    ("m5_exam", "take_exam", "exam:take", False, "/exam/take/{token}", True),
    ("m6_match", "confirm_training", "training:confirm", True, "/training/{bizId}", False),
    ("m7_orch", "confirm_task", "orch:confirm", False, "/orchestrate/tasks/{bizId}", False),
    ("m7_orch", "failed_task", "orch:confirm", False, "/orchestrate/tasks/{bizId}", False),
    # M1 审批流（2026-11-24 补）：pending 申请单 → 审批人待办；审批/驳回/撤销后 _close_stale 自动关闭
    ("m1_perm", "approve_auth", "auth:approve", False, "/approvals", False),
]

# 有权限但本期无数据源可派生的来源（前端据此显示"未接入"，而不是空白）
# m1_perm 已于 2026-11-24 接入（auth_application 审批流落地），移出本表
NOT_CONNECTED: dict = {}

BIZ_LABELS = {
    "fill_profile": "档案待补录",
    "confirm_field": "档案字段待确认",
    "miss_question": "知识库未命中",
    "review_subjective": "测评主观题待复核",
    "confirm_rating": "测评评级待确认",
    "take_exam": "待参加测评",
    "confirm_training": "培训记录待确认",
    "confirm_task": "编排结果待确认",
    "failed_task": "编排任务失败",
    "approve_auth": "权限申请待审批",
}

ACTION_OF = {
    "confirm_field": "confirm_fields",
    "confirm_rating": "confirm_rating",
    "confirm_training": "confirm_training",
    "confirm_task": "confirm_orch",
}


@dataclass
class TodoDraft:
    source: str
    biz_type: str
    biz_id: int
    title: str
    profile_id: Optional[int] = None
    dept_id: Optional[int] = None
    urgency: int = 3
    due_at: Optional[datetime] = None


def _bucket(due_at: Optional[datetime], now: datetime) -> str:
    """逾期→今日→本周→以后（M8.2 默认排序）"""
    if due_at is None:
        return "later"
    if due_at < now:
        return "overdue"
    today_end = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    if due_at < today_end:
        return "today"
    # 周一为一周起点；周日 23:59:59 前算本周
    week_end = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(
        days=7 - now.weekday()
    )
    return "thisWeek" if due_at < week_end else "later"


BUCKET_RANK = {"overdue": 0, "today": 1, "thisWeek": 2, "later": 3}


class TodoService:
    def __init__(self, db: Session):
        self.db = db

    # ==========================================================
    # 同步
    # ==========================================================
    def sync(self, ctx: PermContext) -> dict:
        """幂等同步：产出新待办 + 关闭失效待办。返回统计供排查。

        created 用「同步前后未处理条数差」而不是草稿数：
        UPSERT 每次都把所有存活项重写一遍，草稿数恒等于存活数，
        拿它当「新增」会让每次调用都报 created=N，排查时分不清到底有没有新待办。
        """
        executed: list[tuple[str, str, int, int, int]] = []
        for source, biz_type, perm, _inline, _jump, _personal in BIZ_DEFS:
            if not ctx.has_perm(perm):
                continue
            scanner = getattr(self, f"_scan_{biz_type}", None)
            if scanner is None:
                continue
            before = self._count_open(source, biz_type)
            drafts = scanner(ctx) or []
            self._upsert(drafts)
            self.db.flush()
            # 「待参加测评」是本人视角的待办：只有本人能建、也只有本人能关，
            # 否则 HR（scope=all）同步一次就会把全公司的个人测评任务全关掉
            closed = self._close_stale(
                source, biz_type, [d.biz_id for d in drafts], ctx,
                own_only=(biz_type == "take_exam"),
            )
            after = self._count_open(source, biz_type)
            executed.append((source, biz_type, after - before, closed, after))
        self.db.commit()
        return {
            "scanned": len(executed),
            "created": sum(e[2] for e in executed),
            "closed": sum(e[3] for e in executed),
            "detail": [
                {"source": s, "bizType": b, "created": c, "closed": cl, "alive": a}
                for s, b, c, cl, a in executed
            ],
        }

    def _count_open(self, source: str, biz_type: str) -> int:
        return (
            self.db.query(func.count(TodoItem.id))
            .filter(
                TodoItem.source == source,
                TodoItem.biz_type == biz_type,
                TodoItem.handled_at.is_(None),
            )
            .scalar()
        ) or 0

    def _upsert(self, drafts: list[TodoDraft]) -> None:
        if not drafts:
            return
        rows = [
            {
                "tenant_id": 1,
                "source": d.source,
                "biz_type": d.biz_type,
                "biz_id": d.biz_id,
                "title": d.title[:256],
                "profile_id": d.profile_id,
                "dept_id": d.dept_id,
                "urgency": d.urgency,
                "due_at": d.due_at,
            }
            for d in drafts
        ]
        stmt = mysql_insert(TodoItem).values(rows)
        # 只刷新描述字段；handled_at 保持原值，否则处理完的待办会「复活」
        stmt = stmt.on_duplicate_key_update(
            title=stmt.inserted.title,
            urgency=stmt.inserted.urgency,
            due_at=stmt.inserted.due_at,
            dept_id=stmt.inserted.dept_id,
            profile_id=stmt.inserted.profile_id,
        )
        self.db.execute(stmt)

    def _scope_filter(self, q, ctx: PermContext):
        """todo_item 的行级过滤。dept 范围额外包含 dept_id 为空的全局待办
        （如知识库未命中，它不属于任何部门，但本部门 HR 需要处理）"""
        if ctx.scope_type == "all":
            return q
        if ctx.scope_type == "dept":
            if not ctx.dept_id:
                return q.filter(false())
            return q.filter(
                or_(TodoItem.dept_id == ctx.dept_id, TodoItem.dept_id.is_(None))
            )
        if ctx.profile_id is None:
            return q.filter(false())
        return q.filter(
            or_(
                TodoItem.profile_id == ctx.profile_id,
                and_(TodoItem.profile_id.is_(None), TodoItem.dept_id.is_(None)),
            )
        )

    def _close_stale(
        self, source: str, biz_type: str, alive_ids: list[int], ctx: PermContext,
        own_only: bool = False,
    ) -> int:
        """业务对象已消失（被别人处理/数据变更）时自动关闭，handled_by=0 标记系统行为"""
        q = self.db.query(TodoItem).filter(
            TodoItem.source == source,
            TodoItem.biz_type == biz_type,
            TodoItem.handled_at.is_(None),
        )
        if own_only:
            if ctx.profile_id is None:
                return 0
            q = q.filter(TodoItem.profile_id == ctx.profile_id)
        else:
            q = self._scope_filter(q, ctx)
        if alive_ids:
            q = q.filter(~TodoItem.biz_id.in_(alive_ids))
        return q.update(
            {TodoItem.handled_at: datetime.now(), TodoItem.handled_by: 0},
            synchronize_session=False,
        )

    # ---------- 扫描器 ----------
    def _scan_approve_auth(self, ctx: PermContext) -> list[TodoDraft]:
        """M1 权限审批：pending 申请单 → 审批人（auth:approve）待办。

        due_at 用创建时间 +72h：申请积压超过 3 天标逾期提醒，不用 now()
        （每次同步刷新 now() 会让这条待办永远停在「今日」桶，不出警）。
        审批通过/驳回/撤销后 status != pending，_close_stale 按 biz_id 自动关闭。
        """
        rows = (
            self.db.query(AuthApplication, SysUser, SysRole)
            .join(SysUser, SysUser.id == AuthApplication.applicant_user_id)
            .join(SysRole, SysRole.id == AuthApplication.request_role_id)
            .filter(AuthApplication.status == "pending")
            .order_by(AuthApplication.id.asc())
            .limit(SCAN_LIMIT)
            .all()
        )
        out = []
        for a, user, role in rows:
            out.append(TodoDraft(
                source="m1_perm",
                biz_type="approve_auth",
                biz_id=int(a.id),
                title=f"权限申请待审批：{user.real_name} 申请「{role.name}」",
                profile_id=user.profile_id,
                dept_id=user.dept_id,
                urgency=2,
                due_at=(a.created_at or datetime.now()) + timedelta(hours=72),
            ))
        return out

    def _scan_fill_profile(self, ctx: PermContext) -> list[TodoDraft]:
        """M2 档案：待补录（status=incomplete），超 24 小时标逾期"""
        q = self.db.query(TalentProfile).filter(
            TalentProfile.status == "incomplete",
            TalentProfile.deleted_at.is_(None),
            TalentProfile.subject_type.in_(ctx.subject_types or ["employee", "candidate"]),
        )
        q = apply_scope(q, TalentProfile, ctx)
        out = []
        for p in q.limit(SCAN_LIMIT).all():
            base = p.updated_at or p.created_at or datetime.now()
            out.append(TodoDraft(
                source="m2_file",
                biz_type="fill_profile",
                biz_id=int(p.id),
                title=f"档案待补录：{p.name}（缺 L2 字段，完整度 {float(p.data_completeness or 0) * 100:.0f}%）",
                profile_id=int(p.id),
                dept_id=int(p.dept_id) if p.dept_id else None,
                urgency=2,
                due_at=base + timedelta(hours=24),
            ))
        return out

    def _scan_confirm_field(self, ctx: PermContext) -> list[TodoDraft]:
        """M2 档案：低置信字段待确认。field_confidence 里 < LOW_CONF(0.8) 且未被确认的键"""
        q = self.db.query(TalentProfile).filter(
            TalentProfile.deleted_at.is_(None),
            TalentProfile.field_confidence.isnot(None),
        )
        q = apply_scope(q, TalentProfile, ctx)
        out = []
        for p in q.limit(SCAN_LIMIT).all():
            fc = p.field_confidence or {}
            if not isinstance(fc, dict):
                continue
            low = []
            for k, v in fc.items():
                try:
                    if v is not None and float(v) < LOW_CONF:
                        low.append(k)
                except (TypeError, ValueError):
                    continue
            if not low:
                continue
            base = p.updated_at or p.created_at or datetime.now()
            out.append(TodoDraft(
                source="m2_file",
                biz_type="confirm_field",
                biz_id=int(p.id),
                title=f"字段待确认：{p.name}（{len(low)} 个低置信字段：{'、'.join(_field_label(k) for k in low[:3])}）",
                profile_id=int(p.id),
                dept_id=int(p.dept_id) if p.dept_id else None,
                urgency=2,
                due_at=base + timedelta(hours=24),
            ))
        return out

    def _scan_miss_question(self, ctx: PermContext) -> list[TodoDraft]:
        """M3 知识库：未命中问题按月聚合。当月一条，biz_id=yyyymm"""
        now = datetime.now()
        month_key = now.year * 100 + now.month
        row = (
            self.db.query(func.count(KbMissQuestion.id))
            .filter(KbMissQuestion.status == "open")
            .scalar()
        )
        if not row:
            return []
        return [TodoDraft(
            source="m3_kb",
            biz_type="miss_question",
            biz_id=month_key,
            title=f"本月 {row} 个问题未命中知识库，建议补充文档",
            profile_id=None,
            dept_id=None,          # 全局待办，不归属部门
            urgency=3,
            due_at=None,           # 按月聚合，不单条提醒、不设逾期
        )]

    def _scan_review_subjective(self, ctx: PermContext) -> list[TodoDraft]:
        """M5 测评：待复核主观题。超 48 小时标红（M5.2：超 48h 不进评级统计）"""
        q = (
            self.db.query(ExamTask, TalentProfile)
            .join(TalentProfile, TalentProfile.id == ExamTask.profile_id)
            .filter(
                ExamTask.status.in_(("submitted", "reviewing")),
                TalentProfile.deleted_at.is_(None),
            )
        )
        q = apply_scope(q, TalentProfile, ctx)
        out = []
        for task, prof in q.limit(SCAN_LIMIT).all():
            base = task.submitted_at or task.created_at or datetime.now()
            out.append(TodoDraft(
                source="m5_exam",
                biz_type="review_subjective",
                biz_id=int(task.id),
                title=f"测评复核：{prof.name}（{task.batch_name}）主观题待复核",
                profile_id=int(prof.id),
                dept_id=int(prof.dept_id) if prof.dept_id else None,
                urgency=2,
                due_at=base + timedelta(hours=48),
            ))
        return out

    def _scan_confirm_rating(self, ctx: PermContext) -> list[TodoDraft]:
        """M5 测评：系统评级已出、终评未确认（双轨制 M5.5）"""
        q = (
            self.db.query(ExamRating, TalentProfile)
            .join(TalentProfile, TalentProfile.id == ExamRating.profile_id)
            .filter(
                ExamRating.final_grade.is_(None),
                ExamRating.sys_grade.isnot(None),
                TalentProfile.deleted_at.is_(None),
            )
        )
        q = apply_scope(q, TalentProfile, ctx)
        # 同一人可能有多条待确认评级（多次测评）。全部列出会在待办池里堆成一串
        # 「赵六 S 100」重复项，按人只保留最新一条；处理完这条，下一条会在下次同步补上。
        latest: dict[int, tuple] = {}
        for r, prof in q.limit(SCAN_LIMIT).all():
            cur = latest.get(int(prof.id))
            if cur is None or (r.created_at and cur[0].created_at and r.created_at > cur[0].created_at):
                latest[int(prof.id)] = (r, prof)

        out = []
        for r, prof in latest.values():
            base = r.created_at or datetime.now()
            out.append(TodoDraft(
                source="m5_exam",
                biz_type="confirm_rating",
                biz_id=int(r.id),
                title=f"评级待确认：{prof.name} 系统评级 {r.sys_grade}（{float(r.total_score or 0):.2f} 分）",
                profile_id=int(prof.id),
                dept_id=int(prof.dept_id) if prof.dept_id else None,
                urgency=2,
                due_at=base + timedelta(hours=48),
            ))
        return out

    def _scan_take_exam(self, ctx: PermContext) -> list[TodoDraft]:
        """M5 测评：本人的待作答任务（员工工作台「我的测评任务」）"""
        if ctx.profile_id is None:
            return []
        rows = (
            self.db.query(ExamTask)
            .filter(ExamTask.profile_id == ctx.profile_id, ExamTask.status == "pending")
            .order_by(ExamTask.created_at.desc())
            .limit(SCAN_LIMIT)
            .all()
        )
        out = []
        for t in rows:
            out.append(TodoDraft(
                source="m5_exam",
                biz_type="take_exam",
                biz_id=int(t.id),
                title=f"待参加测评：{t.batch_name}",
                profile_id=ctx.profile_id,
                dept_id=ctx.dept_id,
                urgency=2,
                due_at=t.deadline_at,
            ))
        return out

    def _scan_confirm_training(self, ctx: PermContext) -> list[TodoDraft]:
        """M6 培训：待确认培训记录。按创建时间排，不设硬性逾期（M8.2-附）"""
        q = (
            self.db.query(TrainingRecord, TalentProfile)
            .join(TalentProfile, TalentProfile.id == TrainingRecord.profile_id)
            .filter(
                TrainingRecord.status == "pending",
                TalentProfile.deleted_at.is_(None),
            )
        )
        q = apply_scope(q, TalentProfile, ctx)
        out = []
        for r, prof in q.limit(SCAN_LIMIT).all():
            out.append(TodoDraft(
                source="m6_match",
                biz_type="confirm_training",
                biz_id=int(r.id),
                title=f"培训记录待确认：{prof.name} - {r.name}（申报 {float(r.hours or 0):.1f} 学时）",
                profile_id=int(prof.id),
                dept_id=int(prof.dept_id) if prof.dept_id else None,
                urgency=3,
                due_at=None,
            ))
        return out

    def _orch_target(self, task: OrchTask) -> tuple:
        """按任务类型解释 target：T1→档案，T2→岗位，T3→部门（0=全公司）。
        返回 (展示名, profile_id, dept_id)。T2 误当档案会让标题显示同名档案人名，
        target_id 也常与岗位 id 撞号，必须按 type 区分。"""
        if task.type == "recommend_package":
            pos = (
                self.db.query(PositionModel)
                .filter(PositionModel.id == task.target_id)
                .first()
            )
            if pos is None:
                return f"岗位 {task.target_id}", None, None
            return pos.name, None, int(pos.dept_id) if pos.dept_id else None
        if task.type == "quarterly_review":
            if not task.target_id:
                return "全公司", None, None
            dept = self.db.query(SysDept).filter(SysDept.id == task.target_id).first()
            if dept is None:
                return f"部门 {task.target_id}", None, None
            return dept.name, None, int(dept.id)
        prof = (
            self.db.query(TalentProfile)
            .filter(TalentProfile.id == task.target_id, TalentProfile.deleted_at.is_(None))
            .first()
        )
        if prof is None:
            return f"档案 {task.target_id}", None, None
        return prof.name, int(prof.id), int(prof.dept_id) if prof.dept_id else None

    def _orch_visible(self, ctx: PermContext, profile_id, dept_id) -> bool:
        """编排待办的行级可见性：全公司 > 本部门 > 本人（与档案待办同口径）"""
        if ctx.scope_type == "all":
            return True
        if ctx.scope_type == "dept":
            return dept_id is not None and dept_id == ctx.dept_id
        return profile_id is not None and profile_id == ctx.profile_id

    def _scan_confirm_task(self, ctx: PermContext) -> list[TodoDraft]:
        """M7 编排：结果待确认"""
        q = self.db.query(OrchTask).filter(OrchTask.status == "pending_confirm")
        out = []
        for t in q.limit(SCAN_LIMIT).all():
            name, profile_id, dept_id = self._orch_target(t)
            if not self._orch_visible(ctx, profile_id, dept_id):
                continue
            out.append(TodoDraft(
                source="m7_orch",
                biz_type="confirm_task",
                biz_id=int(t.id),
                title=f"编排结果待确认：{name}（{_task_type_label(t)}，任务号 {t.task_no}）",
                profile_id=profile_id,
                dept_id=dept_id,
                urgency=2,
                due_at=(t.finished_at or t.created_at or datetime.now()) + timedelta(hours=24),
            ))
        return out

    def _scan_failed_task(self, ctx: PermContext) -> list[TodoDraft]:
        """M7 编排：失败任务，立即标红（urgency=1 + due_at=失败发生时间）"""
        q = self.db.query(OrchTask).filter(OrchTask.status == "failed")
        out = []
        for t in q.limit(SCAN_LIMIT).all():
            name, profile_id, dept_id = self._orch_target(t)
            if not self._orch_visible(ctx, profile_id, dept_id):
                continue
            # due_at 用失败发生时间，不能用 now()：每次同步都刷新 now() 会让这条待办
            # 永远停在「今日」桶，逾期小时数也永远是 0——等于把最紧急的一类做成不出警。
            out.append(TodoDraft(
                source="m7_orch",
                biz_type="failed_task",
                biz_id=int(t.id),
                title=f"编排任务失败：{name}（节点 {_node_label(t)}）",
                profile_id=profile_id,
                dept_id=dept_id,
                urgency=1,
                due_at=t.finished_at or t.created_at,
            ))
        return out

    def _scope_orch(self, q, ctx: PermContext):
        """（保留给其它编排查询使用；待办扫描已改用 _orch_target + _orch_visible）"""
        if ctx.scope_type == "all":
            return q
        if ctx.scope_type == "dept":
            if not ctx.dept_id:
                return q.filter(false())
            return q.filter(TalentProfile.dept_id == ctx.dept_id)
        if ctx.profile_id is None:
            return q.filter(false())
        return q.filter(TalentProfile.id == ctx.profile_id)

    # ==========================================================
    # 列表
    # ==========================================================
    def list(
        self,
        ctx: PermContext,
        status: str = "open",
        source: Optional[str] = None,
        group_by: Optional[str] = None,
        page: int = 1,
        page_size: int = 20,
        skip_sync: bool = False,
    ) -> dict:
        sync_stat = None if skip_sync else self.sync(ctx)

        allowed = {b[1]: b for b in BIZ_DEFS if ctx.has_perm(b[2])}

        q = self.db.query(TodoItem)
        if status == "done":
            q = q.filter(TodoItem.handled_at.isnot(None))
        else:
            q = q.filter(TodoItem.handled_at.is_(None))
        q = self._scope_filter(q, ctx)
        if source:
            q = q.filter(TodoItem.source == source)

        rows = q.order_by(TodoItem.created_at.desc()).limit(SCAN_LIMIT).all()
        # 权限兜底：来源有权限才可见（DB 里的历史待办可能来自已收回的权限）
        rows = [r for r in rows if r.biz_type in allowed]

        now = datetime.now()
        items = []
        for r in rows:
            b = allowed[r.biz_type]
            # 本人专属待办（如「待参加测评」）不进别人的池子：
            # HR 的 scope=all 会覆盖全公司，但「我要去答题」不是 HR 的待办
            if b[5] and r.profile_id != ctx.profile_id:
                continue
            inline = b[3]
            jump = b[4]
            jump = jump.replace("{profileId}", str(r.profile_id or ""))
            jump = jump.replace("{bizId}", str(r.biz_id))
            jump = jump.replace("{token}", str(r.biz_id))
            # GA-1：rawRef 把原始标识符（节点键/英文字段名）透给前端做悬浮 chip，
            # 标题保持业务语言。仅两类需要追溯的待办查询，页大小 20 无性能压力
            raw_ref = None
            if r.biz_type == "failed_task" and r.biz_id:
                t = self.db.query(OrchTask).filter(OrchTask.id == int(r.biz_id)).first()
                if t is not None and t.failed_node:
                    raw_ref = f"节点 {t.failed_node}"
            elif r.biz_type == "confirm_field" and r.profile_id:
                p = self.db.query(TalentProfile).filter(TalentProfile.id == int(r.profile_id)).first()
                fc = p.field_confidence if p is not None else None
                if isinstance(fc, dict):
                    raws = []
                    for k, v in fc.items():
                        try:
                            if v is not None and float(v) < LOW_CONF:
                                raws.append(k)
                        except (TypeError, ValueError):
                            continue
                    if raws:
                        raw_ref = "字段 " + "、".join(raws[:3])
            items.append({
                "id": str(r.id),
                "source": r.source,
                "sourceName": SOURCE_NAMES.get(r.source, r.source),
                "bizType": r.biz_type,
                "bizLabel": BIZ_LABELS.get(r.biz_type, r.biz_type),
                "title": r.title,
                "rawRef": raw_ref,
                "urgency": int(r.urgency),
                "dueAt": r.due_at.isoformat() + "+08:00" if r.due_at else None,
                "overdueHours": int((now - r.due_at).total_seconds() // 3600) if r.due_at and r.due_at < now else None,
                "bucket": _bucket(r.due_at, now),
                "inlineAction": ACTION_OF.get(r.biz_type) if inline else None,
                "jumpUrl": None if inline else jump,
                "profileId": str(r.profile_id) if r.profile_id else None,
                "createdAt": r.created_at.isoformat() + "+08:00" if r.created_at else None,
            })

        # 排序：逾期→今日→本周→以后；同桶内紧急度高优先，再按到期时间
        items.sort(key=lambda x: (
            BUCKET_RANK[x["bucket"]], x["urgency"], x["dueAt"] or "9999", x["id"]
        ))

        summary = {
            "overdue": sum(1 for i in items if i["bucket"] == "overdue"),
            "today": sum(1 for i in items if i["bucket"] == "today"),
            "thisWeek": sum(1 for i in items if i["bucket"] == "thisWeek"),
            "later": sum(1 for i in items if i["bucket"] == "later"),
            "total": len(items),
        }

        data = {
            "summary": summary,
            "list": items[(page - 1) * page_size: page * page_size],
            "total": len(items),
            "page": page,
            "pageSize": page_size,
            "sync": sync_stat,
            # 有权限但无数据源的来源，前端显示"未接入"而不是空白
            "notConnected": [
                {"source": s, "sourceName": SOURCE_NAMES.get(s, s), "reason": why}
                for s, why in NOT_CONNECTED.items()
            ],
        }

        if group_by == "source":
            groups: dict[str, list] = {}
            for i in items:
                groups.setdefault(i["source"], []).append(i)
            data["groups"] = [
                {
                    "source": s,
                    "sourceName": SOURCE_NAMES.get(s, s),
                    "count": len(v),
                    "list": v[:page_size],
                }
                for s, v in sorted(groups.items(), key=lambda kv: kv[0])
            ]
        return data

    # ==========================================================
    # 就地处理
    # ==========================================================
    def handle(self, ctx: PermContext, todo_id: int, action: str, payload: Optional[dict]) -> dict:
        q = self.db.query(TodoItem).filter(TodoItem.id == todo_id)
        q = self._scope_filter(q, ctx)
        todo = q.first()
        if not todo:
            raise AppException(status_code=404, detail="待办不存在", code="40401")
        if todo.handled_at is not None:
            raise AppException(status_code=409, detail="该待办已处理", code="40905")

        allowed = {b[1]: b for b in BIZ_DEFS}
        b = allowed.get(todo.biz_type)
        if not b or not ctx.has_perm(b[2]):
            # 返回 404 而不是 403：403 等于告诉对方「这里有东西你碰不到」，
            # 与行级越权统一按「不存在」处理（M1.4 铁律）
            raise AppException(status_code=404, detail="待办不存在", code="40401")
        # 无 talent:write 的用户（员工）只能确认本人档案字段
        if (
            todo.biz_type == "confirm_field"
            and not ctx.has_perm("talent:write")
            and todo.profile_id != ctx.profile_id
        ):
            raise AppException(status_code=403, detail="无权限处理他人档案", code="40300")
        # 本人专属待办同样按「不存在」处理（与行级越权口径一致）
        if b[5] and todo.profile_id != ctx.profile_id:
            raise AppException(status_code=404, detail="待办不存在", code="40401")
        if not b[3] and action != "dismiss":
            raise AppException(
                status_code=400,
                detail="该待办需跳转对应模块处理",
                code="40001",
            )

        payload = payload or {}
        result = {"id": str(todo.id), "action": action}

        if action == "dismiss":
            pass  # 仅关闭
        elif action == "confirm_fields":
            result["detail"] = self._do_confirm_fields(ctx, todo, payload)
        elif action == "confirm_training":
            result["detail"] = self._do_confirm_training(ctx, todo, payload)
        elif action == "confirm_rating":
            result["detail"] = self._do_confirm_rating(ctx, todo, payload)
        elif action == "confirm_orch":
            # 编排待办是跳转型（BIZ_DEFS inline=False），确认动作在 M7 编排任务页完成
            raise AppException(
                status_code=400,
                detail="编排结果请在「任务编排」页确认（该待办需跳转处理）",
                code="40001",
            )
        else:
            raise AppException(status_code=400, detail=f"不支持的操作：{action}", code="40000")

        # 部分处理后仍有剩余项 → 保持待办打开（如 5 个低置信字段只确认了 2 个）
        still_open = False
        if action == "confirm_fields" and todo.profile_id:
            still_open = self._has_low_confidence(todo.profile_id)

        if still_open:
            todo.handled_at = None
            todo.handled_by = None
        else:
            todo.handled_at = datetime.now()
            todo.handled_by = ctx.user_id

        self._write_log(ctx, todo, action)
        self.db.commit()
        result["closed"] = not still_open
        return result

    def _do_confirm_fields(self, ctx: PermContext, todo: TodoItem, payload: dict) -> dict:
        from app.schemas.talent import TalentConfirmRequest
        from app.services.talent_service import TalentService

        if not todo.profile_id:
            raise AppException(status_code=400, detail="待办未关联档案", code="40000")
        # 卡片内只需「一键接受高置信字段」：默认 0.9，避免前端必须传完整字段列表
        req = TalentConfirmRequest(**payload) if payload else TalentConfirmRequest(acceptAllAbove=0.9)
        return TalentService(self.db).confirm_fields(ctx, int(todo.profile_id), req)

    def _do_confirm_training(self, ctx: PermContext, todo: TodoItem, payload: dict) -> dict:
        from app.services.training_service import TrainingService

        status = payload.get("status") or "active"
        return TrainingService(self.db).confirm(ctx, int(todo.biz_id), status)

    def _do_confirm_rating(self, ctx: PermContext, todo: TodoItem, payload: dict) -> dict:
        from app.schemas.exam import RatingConfirmRequest
        from app.services.review_service import ReviewService

        req = RatingConfirmRequest(**payload)
        return ReviewService(self.db).confirm_rating(ctx, int(todo.biz_id), req)

    def _has_low_confidence(self, profile_id: int) -> bool:
        p = self.db.query(TalentProfile).get(profile_id)
        if not p or not isinstance(p.field_confidence, dict):
            return False
        for v in p.field_confidence.values():
            try:
                if v is not None and float(v) < LOW_CONF:
                    return True
            except (TypeError, ValueError):
                continue
        return False

    def _write_log(self, ctx: PermContext, todo: TodoItem, action: str) -> None:
        self.db.add(SysOperationLog(
            tenant_id=1,
            user_id=ctx.user_id,
            user_role=",".join(ctx.roles)[:32] if ctx.roles else None,
            action="update",
            module="m8",
            target_type=f"todo:{todo.source}:{todo.biz_type}",
            target_id=int(todo.id),
            after_val={"action": action},
            result="success",
        ))
