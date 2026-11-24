"""
缺口服务 - M6.4，接口契约 3.8

三层视图（数据来源 gap_record，由 match 计算写入）：
    self  只看自己，**不返回分差 delta**，只给 level（避免焦虑）
    team  只看本部门分级人数与 TOP 成员，不给个人分数
    org   全公司（仅 scope=all 可用）

红线：缺口只用于培训与发展规划，不作为绩效依据——响应里固定带 note。
"""
from typing import Optional

from sqlalchemy import func, and_
from sqlalchemy.orm import Session

from app.core.permission_context import PermContext, apply_scope
from app.exceptions import AppException
from app.models.gap_record import GapRecord
from app.models.talent_profile import TalentProfile
from app.models.training_record import TrainingRecord
from app.services.ability_service import DIM_NAMES, latest_ability, latest_rating

GAP_LEVELS = ["severe", "obvious", "slight", "none"]
NOTE = "仅用于培训与发展规划，不作为绩效依据"
MIN_SAMPLE = 3


class GapService:
    def __init__(self, db: Session):
        self.db = db

    # ---------- 3.8 ----------
    def query(
        self,
        ctx: PermContext,
        view: str,
        profile_id: Optional[str] = None,
        dept_id: Optional[str] = None,
        position_id: Optional[str] = None,
    ) -> dict:
        if view == "self":
            return self._view_self(ctx, profile_id, position_id)
        if view == "team":
            return self._view_team(ctx, dept_id, position_id)
        if view == "org":
            return self._view_org(ctx, position_id)
        raise AppException(status_code=400, detail="view 仅支持 self|team|org", code="40000")

    # ---------- self ----------
    def _view_self(self, ctx: PermContext, profile_id: Optional[str], position_id: Optional[str]) -> dict:
        # 员工只能看自己；管理角色可指定他人（仍需行级可见）
        target = int(profile_id) if profile_id else ctx.profile_id
        if target is None:
            raise AppException(status_code=400, detail="缺少 profileId", code="40000")
        if ctx.is_employee_only and target != ctx.profile_id:
            raise AppException(status_code=404, detail="档案不存在", code="40401")

        q = self.db.query(TalentProfile).filter(
            TalentProfile.id == target, TalentProfile.deleted_at.is_(None)
        )
        q = apply_scope(q, TalentProfile, ctx)
        prof = q.first()
        if not prof:
            raise AppException(status_code=404, detail="档案不存在", code="40401")

        # 数据源：指定岗位取该岗位缺口；否则取最近一次计算结果
        gq = self.db.query(GapRecord).filter(GapRecord.profile_id == target)
        if position_id:
            gq = gq.filter(GapRecord.position_id == int(position_id))
        else:
            latest_at = self.db.query(func.max(GapRecord.computed_at)).filter(
                GapRecord.profile_id == target
            ).scalar()
            if latest_at is not None:
                gq = gq.filter(GapRecord.computed_at == latest_at)

        rows = gq.order_by(GapRecord.delta.desc()).all()

        gaps = [
            {
                "dimCode": r.dim_code,
                "dimName": DIM_NAMES.get(r.dim_code, r.dim_code),
                # 关键：不给 delta，只给分级
                "level": r.level,
            }
            for r in rows if r.level != "none"
        ]

        scores, measured = latest_ability(self.db, target)
        rating = latest_rating(self.db, target)

        trainings = (
            self.db.query(TrainingRecord)
            .filter(TrainingRecord.profile_id == target)
            .order_by(TrainingRecord.created_at.desc()).limit(5).all()
        )

        return {
            "view": "self",
            "gaps": gaps,
            "rating": rating or {"grade": None, "measuredAt": measured.isoformat() if measured else None},
            "relatedTrainings": [
                {"name": t.name, "status": t.status, "dimCode": t.dim_code} for t in trainings
            ],
            "note": NOTE,
        }

    # ---------- team ----------
    def _view_team(self, ctx: PermContext, dept_id: Optional[str], position_id: Optional[str]) -> dict:
        target_dept = int(dept_id) if dept_id else ctx.dept_id
        if target_dept is None:
            raise AppException(status_code=400, detail="缺少 deptId", code="40000")
        # 非全量范围只能看本部门
        if ctx.scope_type != "all" and ctx.dept_id and target_dept != ctx.dept_id:
            raise AppException(status_code=404, detail="部门不存在", code="40401")

        members = (
            self.db.query(TalentProfile)
            .filter(
                TalentProfile.dept_id == target_dept,
                TalentProfile.deleted_at.is_(None),
                TalentProfile.status.in_(["active", "incomplete"]),
            )
            .all()
        )
        member_ids = [m.id for m in members]
        names = {m.id: m.name for m in members}

        # 有测评数据的成员
        with_data = []
        for mid in member_ids:
            scores, _ = latest_ability(self.db, mid)
            if scores:
                with_data.append(mid)

        if len(with_data) < MIN_SAMPLE:
            return {
                "view": "team",
                "deptId": str(target_dept),
                "deptName": None,
                "insufficientSample": True,
                "headcountWithData": len(with_data),
                "headcountNoData": len(member_ids) - len(with_data),
                "dimensions": [],
                "note": NOTE,
            }

        # 汇总各维度分级
        dim_stats: dict = {d: {l: 0 for l in GAP_LEVELS} for d in DIM_NAMES}
        top_members: dict = {d: [] for d in DIM_NAMES}

        for mid in with_data:
            gq = self.db.query(GapRecord).filter(GapRecord.profile_id == mid)
            if position_id:
                gq = gq.filter(GapRecord.position_id == int(position_id))
            else:
                latest_at = self.db.query(func.max(GapRecord.computed_at)).filter(
                    GapRecord.profile_id == mid
                ).scalar()
                if latest_at is not None:
                    gq = gq.filter(GapRecord.computed_at == latest_at)

            for r in gq.all():
                if r.dim_code not in dim_stats:
                    continue
                dim_stats[r.dim_code][r.level] += 1
                if r.level in ("severe", "obvious"):
                    top_members[r.dim_code].append(
                        {"profileId": str(mid), "name": names.get(mid), "level": r.level}
                    )

        dimensions = []
        for dim, stats in dim_stats.items():
            if sum(stats.values()) == 0:
                continue
            dimensions.append({
                "dimCode": dim,
                "dimName": DIM_NAMES.get(dim, dim),
                **stats,
                "topMembers": top_members[dim][:3],
            })

        from app.models.sys_dept import SysDept
        dept = self.db.query(SysDept).get(target_dept)

        return {
            "view": "team",
            "deptId": str(target_dept),
            "deptName": dept.name if dept else None,
            "headcountWithData": len(with_data),
            "headcountNoData": len(member_ids) - len(with_data),
            "dimensions": dimensions,
            "insufficientSample": False,
            "note": NOTE,
        }

    # ---------- org ----------
    def _view_org(self, ctx: PermContext, position_id: Optional[str]) -> dict:
        if ctx.scope_type != "all":
            raise AppException(status_code=403, detail="无全公司视图权限", code="40300")

        q = self.db.query(TalentProfile).filter(
            TalentProfile.deleted_at.is_(None),
            TalentProfile.status.in_(["active", "incomplete"]),
            TalentProfile.leave_date.is_(None),
        )
        total = q.count()

        with_data = 0
        dim_stats: dict = {d: {l: 0 for l in GAP_LEVELS} for d in DIM_NAMES}

        for (mid,) in self.db.query(TalentProfile.id).filter(
            TalentProfile.deleted_at.is_(None),
            TalentProfile.status.in_(["active", "incomplete"]),
            TalentProfile.leave_date.is_(None),
        ).all():
            scores, _ = latest_ability(self.db, mid)
            if not scores:
                continue
            with_data += 1
            gq = self.db.query(GapRecord).filter(GapRecord.profile_id == mid)
            if position_id:
                gq = gq.filter(GapRecord.position_id == int(position_id))
            for r in gq.all():
                if r.dim_code in dim_stats:
                    dim_stats[r.dim_code][r.level] += 1

        dimensions = [
            {"dimCode": d, "dimName": DIM_NAMES.get(d, d), **s}
            for d, s in dim_stats.items() if sum(s.values()) > 0
        ]

        return {
            "view": "org",
            "headcountWithData": with_data,
            "headcountNoData": total - with_data,
            "dimensions": dimensions,
            "insufficientSample": with_data < MIN_SAMPLE,
            "note": NOTE,
        }
