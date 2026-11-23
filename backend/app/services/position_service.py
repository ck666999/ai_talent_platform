"""
岗位服务 - M6.1，接口契约 3.1-3.4
流程：业务负责人提交（draft）→ HR 发布（published）
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import or_, func
from sqlalchemy.orm import Session

from app.core.permission_context import PermContext
from app.exceptions import AppException
from app.models.match_result import MatchResult
from app.models.position_model import PositionModel
from app.models.position_requirement import PositionRequirement

MIN_REQUIREMENTS = 3
VALID_CATEGORIES = {"tech", "sales", "function", "management"}


class PositionService:
    def __init__(self, db: Session):
        self.db = db

    # ---------- 可见范围 ----------
    def _base_query(self, ctx: PermContext):
        """
        岗位的可见性不套用档案的 scope=self（否则员工只看得到"id=自己档案号"的岗位）。
        规则：all → 全部；有部门 → 本部门 + 已发布；其余 → 仅已发布。
        """
        q = self.db.query(PositionModel).filter(PositionModel.deleted_at.is_(None))
        if ctx.scope_type == "all":
            return q
        if ctx.dept_id:
            return q.filter(
                or_(PositionModel.dept_id == ctx.dept_id, PositionModel.status == "published")
            )
        return q.filter(PositionModel.status == "published")

    # ---------- 3.1 列表 ----------
    def list_positions(
        self,
        ctx: PermContext,
        page: int,
        page_size: int,
        status: Optional[str] = None,
        dept_id: Optional[str] = None,
        category: Optional[str] = None,
        keyword: Optional[str] = None,
    ) -> dict:
        q = self._base_query(ctx)
        if status:
            q = q.filter(PositionModel.status == status)
        if dept_id:
            q = q.filter(PositionModel.dept_id == int(dept_id))
        if category:
            q = q.filter(PositionModel.category == category)
        if keyword:
            kw = f"%{keyword}%"
            q = q.filter(
                or_(PositionModel.name.like(kw), PositionModel.jd_text.like(kw))
            )

        total = q.count()
        rows = (
            q.order_by(PositionModel.updated_at.desc())
            .offset((page - 1) * page_size).limit(page_size).all()
        )

        # matchedCount 一次聚合
        ids = [r.id for r in rows]
        counts = {}
        if ids:
            counts = dict(
                self.db.query(MatchResult.position_id, func.count(MatchResult.id))
                .filter(MatchResult.position_id.in_(ids))
                .group_by(MatchResult.position_id).all()
            )

        from app.models.sys_dept import SysDept
        dept_ids = [r.dept_id for r in rows if r.dept_id]
        dept_names = {}
        if dept_ids:
            dept_names = dict(
                self.db.query(SysDept.id, SysDept.name)
                .filter(SysDept.id.in_(dept_ids)).all()
            )

        return {
            "list": [
                {
                    "id": str(r.id),
                    "name": r.name,
                    "deptId": str(r.dept_id) if r.dept_id else None,
                    "deptName": dept_names.get(r.dept_id),
                    "level": r.level,
                    "category": r.category,
                    "status": r.status,
                    "matchedCount": counts.get(r.id, 0),
                    # 契约 3.3 要求编辑时传 version，但列表原先不返回 → 前端拿不到版本号
                    "version": r.version,
                    "weightVersion": r.weight_version,
                    "publishedAt": r.published_at.isoformat() + "+08:00" if r.published_at else None,
                    "updatedAt": r.updated_at.isoformat() + "+08:00" if r.updated_at else None,
                }
                for r in rows
            ],
            "total": total,
            "page": page,
            "pageSize": page_size,
        }

    # ---------- 3.2 创建 ----------
    def create_position(self, ctx: PermContext, payload) -> PositionModel:
        if payload.category not in VALID_CATEGORIES:
            raise AppException(status_code=400, detail="岗位类别非法", code="40000")
        if len(payload.requirements) < MIN_REQUIREMENTS:
            raise AppException(
                status_code=400,
                detail=f"能力要求至少 {MIN_REQUIREMENTS} 项（当前 {len(payload.requirements)} 项）",
                code="40000",
            )
        self._validate_dims(payload.requirements)

        pos = PositionModel(
            tenant_id=1,
            name=payload.name,
            dept_id=int(payload.deptId) if payload.deptId else ctx.dept_id,
            level=payload.level,
            category=payload.category,
            status="draft",
            jd_text=payload.jdText,
            hard_gates=payload.hardGates.model_dump() if payload.hardGates else None,
            skill_prefs=payload.skillPrefs.model_dump() if payload.skillPrefs else None,
            version=0,
            weight_version="v1",
            created_by=ctx.user_id,
        )
        self.db.add(pos)
        self.db.flush()

        for item in payload.requirements:
            self.db.add(PositionRequirement(
                position_id=pos.id,
                dim_code=item.dimCode,
                min_score=item.minScore,
                expect_score=item.expectScore,
                weight=item.weight,
            ))
        self.db.commit()
        self.db.refresh(pos)
        return pos

    def _validate_dims(self, requirements):
        seen = set()
        for r in requirements:
            if r.dimCode in seen:
                raise AppException(status_code=400, detail=f"维度重复：{r.dimCode}", code="40000")
            seen.add(r.dimCode)
            if r.expectScore <= 0:
                raise AppException(status_code=400, detail="期望分必须大于 0", code="40000")
            if r.weight <= 0:
                raise AppException(status_code=400, detail="权重必须大于 0", code="40000")

    # ---------- 3.3 更新 ----------
    def update_position(self, ctx: PermContext, position_id: int, payload) -> int:
        pos = (
            self.db.query(PositionModel)
            .filter(PositionModel.id == position_id, PositionModel.deleted_at.is_(None))
            .first()
        )
        if not pos:
            raise AppException(status_code=404, detail="岗位不存在", code="40401")

        if payload.version != pos.version:
            raise AppException(status_code=409, detail="岗位已被修改，请刷新后重试", code="40904")

        # 已发布岗位修改需 position:publish；草稿 position:write 即可
        if pos.status == "published" and "position:publish" not in ctx.perms:
            raise AppException(
                status_code=403, detail="已发布岗位需 HR 负责人权限才能修改", code="40300"
            )

        if payload.name is not None:
            pos.name = payload.name
        if payload.deptId is not None:
            pos.dept_id = int(payload.deptId)
        if payload.level is not None:
            pos.level = payload.level
        if payload.category is not None:
            if payload.category not in VALID_CATEGORIES:
                raise AppException(status_code=400, detail="岗位类别非法", code="40000")
            pos.category = payload.category
        if payload.jdText is not None:
            pos.jd_text = payload.jdText
        if payload.hardGates is not None:
            pos.hard_gates = payload.hardGates.model_dump()
        if payload.skillPrefs is not None:
            pos.skill_prefs = payload.skillPrefs.model_dump()
        if payload.status is not None:
            pos.status = payload.status

        weight_changed = False
        if payload.requirements is not None:
            if len(payload.requirements) < MIN_REQUIREMENTS:
                raise AppException(
                    status_code=400,
                    detail=f"能力要求至少 {MIN_REQUIREMENTS} 项",
                    code="40000",
                )
            self._validate_dims(payload.requirements)
            self.db.query(PositionRequirement).filter(
                PositionRequirement.position_id == position_id
            ).delete(synchronize_session=False)
            for item in payload.requirements:
                self.db.add(PositionRequirement(
                    position_id=position_id,
                    dim_code=item.dimCode,
                    min_score=item.minScore,
                    expect_score=item.expectScore,
                    weight=item.weight,
                ))
            weight_changed = True

        # 权重或要求变更 → weight_version +1，历史匹配保留旧版本号（契约 3.3）
        if weight_changed or payload.hardGates is not None:
            n = int((pos.weight_version or "v1").lstrip("v") or 1) + 1
            pos.weight_version = f"v{n}"

        pos.version = pos.version + 1
        self.db.commit()
        self.db.refresh(pos)
        return pos.version

    # ---------- 3.4 发布 ----------
    def publish(self, ctx: PermContext, position_id: int) -> dict:
        pos = (
            self.db.query(PositionModel)
            .filter(PositionModel.id == position_id, PositionModel.deleted_at.is_(None))
            .first()
        )
        if not pos:
            raise AppException(status_code=404, detail="岗位不存在", code="40401")

        missing = self._check_completeness(pos)
        if missing:
            raise AppException(
                status_code=400,
                detail="岗位模型不完整：" + "；".join(missing),
                code="40000",
            )

        pos.status = "published"
        pos.published_by = ctx.user_id
        pos.published_at = datetime.now()
        pos.version = pos.version + 1
        self.db.commit()
        self.db.refresh(pos)
        return {
            "status": pos.status,
            "publishedAt": pos.published_at.isoformat() + "+08:00",
        }

    def _check_completeness(self, pos: PositionModel) -> list[str]:
        missing = []
        if not pos.name:
            missing.append("缺少岗位名称")
        if not pos.category:
            missing.append("缺少岗位类别")
        reqs = self._load_reqs(pos.id)
        if len(reqs) < MIN_REQUIREMENTS:
            missing.append(f"能力要求少于 {MIN_REQUIREMENTS} 项（当前 {len(reqs)} 项）")
        return missing

    def _load_reqs(self, position_id: int) -> list:
        return (
            self.db.query(PositionRequirement)
            .filter(PositionRequirement.position_id == position_id).all()
        )
