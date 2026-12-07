"""
人才档案服务 - M2 核心业务
对应接口契约 2.4 / 2.5 / 2.6 / 2.7 / 2.8 / 2.12

职责边界：
  - 只做档案本身的读写与状态流转
  - 标签计算委托 tag_service；查重委托 duplicate_service；问答委托 qa_service
  - 不在本层做脱敏（脱敏在 utils.masking，由 router 组装时调用）
"""
from datetime import datetime, date
from decimal import Decimal, InvalidOperation
from typing import Optional

from sqlalchemy import or_, and_, false
from sqlalchemy.orm import Session

from app.core.permission_context import PermContext, apply_scope
from app.exceptions import AppException
from app.models.talent_profile import TalentProfile
from app.models.talent_work_exp import TalentWorkExp
from app.models.talent_edu import TalentEdu
from app.models.talent_change_log import TalentChangeLog
from app.models.talent_tag_rel import TalentTagRel
from app.services.tag_service import TagService


# L1 准入必填 / L2 可用必填（M2 D2.2）
L1_FIELDS = ["name"]
L2_FIELDS = ["highest_edu", "work_years", "latest_company", "latest_position"]
# 应届生豁免的 L2 字段
L2_EXEMPT_FOR_FRESH = ["latest_company", "latest_position"]

# 允许通过 PUT 更新的字段（白名单，防越权写 status/dept_id 等）
WRITABLE_FIELDS = {
    "phone", "email", "city", "gender", "birth_month",
    "highest_edu", "major", "grad_month",
    "work_years", "latest_company", "latest_position", "industry",
    "expect_position", "expect_city", "expect_salary_min", "expect_salary_max",
    "available_date", "address_city", "address_district",
}

# camelCase -> snake_case（接口契约用小驼峰）
CAMEL_MAP = {
    "phone": "phone", "email": "email", "city": "city", "gender": "gender",
    "birthMonth": "birth_month",
    # 教育：L2 判定字段，补齐后可让 incomplete 自动转 active
    "highestEdu": "highest_edu", "major": "major", "gradMonth": "grad_month",
    "addressCity": "address_city", "addressDistrict": "address_district",
    "position": "expect_position", "salaryMin": "expect_salary_min",
    "salaryMax": "expect_salary_max", "availableDate": "available_date",
    "latestCompany": "latest_company", "latestPosition": "latest_position",
    "workYears": "work_years", "industry": "industry",
}

# 分组专属映射：同名 key 在不同分组落到不同列（如 expectation.city -> expect_city，而非 basic.city）
GROUP_FIELD_MAP = {
    "expectation": {"city": "expect_city"},
}

NUMERIC_FIELDS = {"work_years", "expect_salary_min", "expect_salary_max", "current_salary"}
DATE_FIELDS = {"available_date"}


def _to_decimal(v) -> Optional[Decimal]:
    if v is None or v == "":
        return None
    try:
        return Decimal(str(v))
    except (InvalidOperation, ValueError):
        raise AppException(status_code=400, detail="数值格式不正确", code="40000")


def _to_date(v) -> Optional[date]:
    if v is None or v == "":
        return None
    if isinstance(v, date):
        return v
    try:
        return datetime.strptime(str(v), "%Y-%m-%d").date()
    except ValueError:
        raise AppException(status_code=400, detail="日期格式应为 YYYY-MM-DD", code="40000")


def compute_completeness(p: TalentProfile) -> tuple[float, list[str]]:
    """
    计算完整度并返回缺失的 L2 字段。
    L2 判定含应届生豁免：has_work_exp=0 时 latest_company / latest_position 不计缺失。
    """
    missing_l2 = []
    for f in L2_FIELDS:
        if p.has_work_exp == 0 and f in L2_EXEMPT_FOR_FRESH:
            continue
        if getattr(p, f) in (None, ""):
            missing_l2.append(f)

    # 分母：基本信息 8 + 教育 3 + 工作 4 + 期望 4 + 地址 2（应届生按豁免后计）
    total = 21
    filled = 0
    for f in [
        "name", "phone", "email", "gender", "birth_month", "city",
        "highest_edu", "major", "grad_month",
        "work_years", "latest_company", "latest_position", "industry",
        "expect_position", "expect_city", "expect_salary_min", "expect_salary_max",
        "address_city", "address_district", "available_date",
    ]:
        if getattr(p, f) not in (None, ""):
            filled += 1
    if p.has_work_exp == 0:
        total -= 2  # 应届生：两项豁免，不进分母
    return round(filled / total, 3), missing_l2


class TalentService:
    def __init__(self, db: Session):
        self.db = db

    # ---------- 内部 ----------
    def _base_query(self, ctx: PermContext, cross_dept: bool = False):
        q = self.db.query(TalentProfile).filter(TalentProfile.deleted_at.is_(None))
        # 已合并的旧档案不参与列表/检索/匹配（M2 D4.2）
        q = q.filter(TalentProfile.status != "merged")
        return apply_scope(q, TalentProfile, ctx, cross_dept)

    def _write_change_log(
        self, profile_id: int, field: str, old, new, source: str, user_id: int
    ):
        self.db.add(
            TalentChangeLog(
                profile_id=profile_id,
                field_name=field,
                old_value=None if old is None else str(old),
                new_value=None if new is None else str(new),
                source=source,
                changed_by=user_id,
            )
        )

    # ---------- 2.4 列表 ----------
    def list_talents(
        self,
        ctx: PermContext,
        page: int,
        page_size: int,
        subject_type: Optional[str] = None,
        status: Optional[str] = None,
        dept_id: Optional[str] = None,
        keyword: Optional[str] = None,
        batch_name: Optional[str] = None,
        edu: Optional[str] = None,
    ) -> dict:
        q = self._base_query(ctx)

        if subject_type:
            q = q.filter(TalentProfile.subject_type == subject_type)
        if status:
            q = q.filter(TalentProfile.status == status)
        if dept_id:
            # 越权传别的部门：作用域过滤已生效，结果自然为空（不报 403，防泄露）
            q = q.filter(TalentProfile.dept_id == int(dept_id))
        if batch_name:
            q = q.filter(TalentProfile.source_batch == batch_name)
        if edu:
            q = q.filter(TalentProfile.highest_edu == edu)
        if keyword:
            kw = f"%{keyword}%"
            q = q.filter(
                or_(
                    TalentProfile.name.like(kw),
                    TalentProfile.latest_company.like(kw),
                    TalentProfile.latest_position.like(kw),
                )
            )

        total = q.count()
        rows = (
            q.order_by(TalentProfile.updated_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
        return {"list": rows, "total": total, "page": page, "pageSize": page_size}

    # ---------- 2.5 详情 ----------
    def get_profile(self, ctx: PermContext, profile_id: int) -> TalentProfile:
        p = (
            self._base_query(ctx)
            .filter(TalentProfile.id == profile_id)
            .first()
        )
        if p is None:
            # 无权限与不存在统一返回 404（M1.4 五类出口）
            raise AppException(status_code=404, detail="档案不存在", code="40401")
        return p

    def get_work_exps(self, profile_id: int) -> list:
        return (
            self.db.query(TalentWorkExp)
            .filter(TalentWorkExp.profile_id == profile_id, TalentWorkExp.deleted_at.is_(None))
            .order_by(TalentWorkExp.sort_no.asc(), TalentWorkExp.start_month.desc())
            .all()
        )

    def get_edus(self, profile_id: int) -> list:
        return (
            self.db.query(TalentEdu)
            .filter(TalentEdu.profile_id == profile_id, TalentEdu.deleted_at.is_(None))
            .order_by(TalentEdu.end_month.desc())
            .all()
        )

    # ---------- 2.6 更新 ----------
    def update_profile(self, ctx: PermContext, profile_id: int, payload) -> int:
        p = self.get_profile(ctx, profile_id)

        if payload.version != p.version:
            raise AppException(
                status_code=409, detail="数据已被修改，请刷新后重试", code="40904"
            )

        patches: dict = {}
        # 按分组遍历：expectation.city 需落到 expect_city，不能落到 basic.city
        for group_name, group in (
            ("basic", payload.basic),
            ("expectation", payload.expectation),
            ("work", payload.work),
        ):
            if group is None:
                continue
            for k, v in group.model_dump(exclude_unset=True).items():
                attr = GROUP_FIELD_MAP.get(group_name, {}).get(k) or CAMEL_MAP.get(k)
                if attr and attr in WRITABLE_FIELDS:
                    patches[attr] = v

        if not patches:
            return p.version

        for attr, raw in patches.items():
            old = getattr(p, attr)
            if attr in NUMERIC_FIELDS:
                new = _to_decimal(raw)
            elif attr in DATE_FIELDS:
                new = _to_date(raw)
            else:
                new = raw
            if str(old) == str(new):
                continue
            setattr(p, attr, new)
            self._write_change_log(
                profile_id, attr, old, new,
                "manual", ctx.user_id,
            )

        # 状态重算：缺 L2 → incomplete；齐全 → active（仅对已入库档案）
        if p.status in ("active", "incomplete"):
            completeness, missing_l2 = compute_completeness(p)
            p.data_completeness = completeness
            p.status = "incomplete" if missing_l2 else "active"

        p.version = p.version + 1
        p.updated_by = ctx.user_id

        # 触发标签重算（locked 的不会被覆盖）
        self.db.flush()
        TagService(self.db).recalc_rules(p, ctx.user_id)

        self.db.commit()
        self.db.refresh(p)
        return p.version

    # ---------- 2.7 确认低置信字段 ----------
    def confirm_fields(self, ctx: PermContext, profile_id: int, payload) -> dict:
        p = self.get_profile(ctx, profile_id)
        fc = dict(p.field_confidence or {})

        for item in payload.fields:
            attr = CAMEL_MAP.get(item.name, item.name)
            # value 缺省（None）= 只确认置信度、不修改字段值。
            # 详情页对「未改动」的行和无明文权限的脱敏字段都只传 name；
            # 若把 None 写进档案会把真实手机号 / 薪资清空（M2 D2.7 数据保护）。
            # 显式传空串 "" 仍表示用户主动清空该字段，语义保持不变。
            if item.value is not None and attr in WRITABLE_FIELDS:
                old = getattr(p, attr)
                new = item.value
                if attr in NUMERIC_FIELDS:
                    new = _to_decimal(new)
                elif attr in DATE_FIELDS:
                    new = _to_date(new)
                if str(old) != str(new):
                    setattr(p, attr, new)
                    self._write_change_log(profile_id, attr, old, new, "manual", ctx.user_id)
            # 确认即视为高置信
            if item.name in fc:
                fc[item.name] = 1.0

        # 批量接受高置信字段
        if payload.acceptAllAbove is not None:
            for name, conf in list(fc.items()):
                try:
                    if conf is not None and float(conf) >= payload.acceptAllAbove:
                        fc[name] = 1.0
                except (TypeError, ValueError):
                    continue

        p.field_confidence = fc

        # L1 校验：缺则不允许推到 active
        if not p.name or (not p.phone and not p.email):
            missing = []
            if not p.name:
                missing.append("name")
            if not p.phone and not p.email:
                missing.append("phone/email")
            raise AppException(
                status_code=400,
                detail="缺少 L1 必填字段",
                code="40000",
            )

        completeness, missing_l2 = compute_completeness(p)
        p.data_completeness = completeness
        p.status = "incomplete" if missing_l2 else "active"
        p.version = p.version + 1
        p.updated_by = ctx.user_id

        self.db.flush()
        TagService(self.db).recalc_rules(p, ctx.user_id)
        self.db.commit()
        self.db.refresh(p)

        remaining = sum(
            1 for k, v in (p.field_confidence or {}).items()
            if v is not None and float(v) < 0.8
        )
        return {
            "status": p.status,
            "completeness": float(p.data_completeness or 0),
            "remainingLowConfidence": remaining,
        }

    # ---------- 2.8 检索 ----------
    def search(
        self,
        ctx: PermContext,
        q: str,
        mode: str,
        city: Optional[str],
        edu: Optional[str],
        work_years_min: Optional[float],
        work_years_max: Optional[float],
        cross_dept: bool,
        page: int,
        page_size: int,
    ) -> dict:
        """
        先权限过滤，再检索（M2 D5.1）。
        语义部分依赖 Milvus，本期未接入时降级为字段匹配并置 degraded=true。
        """
        base = self._base_query(ctx, cross_dept)

        if city:
            base = base.filter(TalentProfile.city == city)
        if edu:
            base = base.filter(TalentProfile.highest_edu == edu)
        if work_years_min is not None:
            base = base.filter(TalentProfile.work_years >= work_years_min)
        if work_years_max is not None:
            base = base.filter(TalentProfile.work_years <= work_years_max)

        # 字段匹配：姓名 / 公司 / 职位 / 技能 命中
        kw = f"%{q}%"
        field_hit = base.filter(
            or_(
                TalentProfile.name.like(kw),
                TalentProfile.latest_company.like(kw),
                TalentProfile.latest_position.like(kw),
                TalentProfile.expect_position.like(kw),
                TalentProfile.industry.like(kw),
            )
        )

        rows = (
            field_hit.order_by(TalentProfile.updated_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
        total = field_hit.count()

        # 语义能力未接入 → 降级标记（前端顶部黄条提示，不静默变差）
        degraded = mode in ("hybrid", "semantic")

        items = []
        for p in rows:
            items.append({
                "id": str(p.id),
                "name": p.name,
                "city": p.city,
                "latestCompany": p.latest_company,
                "highestEdu": p.highest_edu,
                "hitType": "field",
                "hitSnippet": f"{p.latest_position or ''} @ {p.latest_company or ''}".strip(" @"),
                "score": None,
            })

        return {
            "list": items,
            "total": total,
            "page": page,
            "pageSize": page_size,
            "degraded": degraded,
        }

    # ---------- 2.16 候选人转员工（显式操作） ----------
    def convert_to_employee(self, ctx: PermContext, profile_id: int) -> dict:
        """候选人档案显式转为员工档案（单向 candidate -> employee）。

        只改档案类型，不自动建账号/分配角色——账号绑定属用户管理流程。
        已是 employee 时幂等返回，避免前端状态过时导致误报。
        """
        p = self.get_profile(ctx, profile_id)  # 权限 + 存在性校验（merged 已被过滤）
        if p.subject_type == "employee":
            return {
                "profileId": profile_id,
                "subjectType": "employee",
                "version": p.version,
                "alreadyEmployee": True,
            }
        if p.subject_type != "candidate":
            raise AppException(
                status_code=400, detail="仅候选人档案可转为员工", code="40000"
            )
        old = p.subject_type
        p.subject_type = "employee"
        p.version = p.version + 1
        p.updated_by = ctx.user_id
        self._write_change_log(
            profile_id, "subject_type", old, "employee", "manual", ctx.user_id
        )
        self.db.commit()
        self.db.refresh(p)
        return {
            "profileId": profile_id,
            "subjectType": p.subject_type,
            "version": p.version,
            "alreadyEmployee": False,
        }

    # ---------- 2.12 历史 ----------
    def get_history(
        self, ctx: PermContext, profile_id: int, page: int, page_size: int,
        field: Optional[str] = None,
    ) -> dict:
        self.get_profile(ctx, profile_id)  # 权限校验
        q = self.db.query(TalentChangeLog).filter(TalentChangeLog.profile_id == profile_id)
        if field:
            q = q.filter(TalentChangeLog.field_name == field)
        total = q.count()
        rows = (
            q.order_by(TalentChangeLog.changed_at.desc(), TalentChangeLog.id.desc())
            .offset((page - 1) * page_size).limit(page_size).all()
        )
        return {
            "list": [
                {
                    "fieldName": r.field_name,
                    "oldValue": r.old_value,
                    "newValue": r.new_value,
                    "source": r.source,
                    "changedBy": str(r.changed_by) if r.changed_by else None,
                    "changedByName": None,
                    "changedAt": r.changed_at.isoformat() + "+08:00" if r.changed_at else None,
                }
                for r in rows
            ],
            "total": total,
            "page": page,
            "pageSize": page_size,
        }
