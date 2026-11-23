"""
培训履历服务 - M6.5 / M6.7，接口契约 3.9

本期降级为「培训履历记录」（甲方暂无课程库）：
    - 不做课程清单、不做自动推荐
    - employee 自填 → 上级/HR 确认生效（pending → active）
    - 学时区分「申报」与「已校验」，报表不得混算
"""
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.permission_context import PermContext
from app.exceptions import AppException
from app.models.talent_profile import TalentProfile
from app.models.training_record import TrainingRecord
from app.services.ability_service import DIM_NAMES


def _to_date(v: Optional[str]):
    if not v:
        return None
    from datetime import datetime as _dt
    try:
        return _dt.strptime(v, "%Y-%m-%d").date()
    except ValueError:
        raise AppException(status_code=400, detail="日期格式应为 YYYY-MM-DD", code="40000")


class TrainingService:
    def __init__(self, db: Session):
        self.db = db

    # ---------- 3.9 提交 ----------
    def create(self, ctx: PermContext, payload) -> TrainingRecord:
        # 员工提交必须绑定本人档案；HR/管理员可代录（用 submitFor 场景后续扩展）
        profile_id = ctx.profile_id
        if profile_id is None:
            raise AppException(
                status_code=400,
                detail="当前账号未绑定档案，无法提交培训记录",
                code="40000",
            )

        if payload.dimCode and payload.dimCode not in DIM_NAMES:
            raise AppException(status_code=400, detail="能力维度非法", code="40000")

        rec = TrainingRecord(
            tenant_id=1,
            profile_id=profile_id,
            name=payload.name,
            provider=payload.provider,
            start_date=_to_date(payload.startDate),
            end_date=_to_date(payload.endDate),
            hours=Decimal(str(payload.hours)) if payload.hours is not None else None,
            verified_hours=None,  # 由系统内嵌播放器/考试上报，不由员工自填
            cert_file_id=int(payload.certFileId) if payload.certFileId else None,
            dim_code=payload.dimCode,
            status="pending",
            submitted_by=ctx.user_id,
        )
        self.db.add(rec)
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            raise AppException(
                status_code=409, detail="同名同开始日期的培训记录已存在", code="40900"
            )
        self.db.refresh(rec)
        return rec

    # ---------- 确认 / 撤销 ----------
    def confirm(self, ctx: PermContext, record_id: int, status: str) -> dict:
        if status not in ("active", "revoked"):
            raise AppException(status_code=400, detail="status 仅支持 active|revoked", code="40000")

        rec = self.db.query(TrainingRecord).get(record_id)
        if not rec:
            raise AppException(status_code=404, detail="培训记录不存在", code="40401")

        rec.status = status
        rec.confirmed_by = ctx.user_id
        rec.confirmed_at = datetime.now()
        self.db.commit()
        return {"id": str(rec.id), "status": rec.status}

    # ---------- 列表 ----------
    def list_records(self, ctx: PermContext, profile_id: Optional[int] = None,
                     page: int = 1, page_size: int = 20) -> dict:
        # 员工只能看自己；HR/业务负责人不传 profileId 时看全部（用于批量审阅）
        # 之前写成「不传就用 ctx.profile_id」，会导致 HR 账号一旦绑定档案就只能看自己那条
        if ctx.is_employee_only:
            target = ctx.profile_id
        else:
            target = profile_id

        q = self.db.query(TrainingRecord)
        if target:
            q = q.filter(TrainingRecord.profile_id == target)

        total = q.count()
        rows = (
            q.order_by(TrainingRecord.created_at.desc())
            .offset((page - 1) * page_size).limit(page_size).all()
        )
        # 列表展示需要姓名，只给 profileId 时 HR 得自己去档案页对照，不实用
        name_map = {}
        pids = {r.profile_id for r in rows if r.profile_id}
        if pids:
            name_map = {
                p.id: p.name
                for p in self.db.query(TalentProfile).filter(TalentProfile.id.in_(pids)).all()
            }
        return {
            "list": [
                {
                    "id": str(r.id),
                    "profileId": str(r.profile_id),
                    "profileName": name_map.get(r.profile_id),
                    "name": r.name,
                    "provider": r.provider,
                    "startDate": r.start_date.isoformat() if r.start_date else None,
                    "endDate": r.end_date.isoformat() if r.end_date else None,
                    # 两类学时分开展示，混算会让数据不可比（M6.7）
                    "verifiedHours": float(r.verified_hours) if r.verified_hours is not None else None,
                    "declaredHours": float(r.hours) if r.hours is not None else None,
                    "dimCode": r.dim_code,
                    "status": r.status,
                    "createdAt": r.created_at.isoformat() + "+08:00" if r.created_at else None,
                }
                for r in rows
            ],
            "total": total,
            "page": page,
            "pageSize": page_size,
        }
