"""
查重与合并 - M2 D4.1 / D4.2，接口契约 2.9 / 2.10 / 2.11

三通道分级：
    strong 手机号/邮箱精确相同（或向量 ≥0.92）
    medium 姓名 + 最近公司相同
    weak   向量 0.85–0.92
阈值可配置（VECTOR_STRONG / VECTOR_WEAK），向量通道待 Milvus 接入。
"""
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.core.permission_context import PermContext
from app.exceptions import AppException
from app.models.talent_duplicate_log import TalentDuplicateLog
from app.models.talent_profile import TalentProfile
from app.models.talent_work_exp import TalentWorkExp
from app.models.talent_edu import TalentEdu
from app.models.talent_skill import TalentSkill
from app.models.talent_tag_rel import TalentTagRel
from app.models.talent_change_log import TalentChangeLog

VECTOR_STRONG = 0.92
VECTOR_WEAK = 0.85
UNDO_WINDOW_HOURS = 24


class DuplicateService:
    def __init__(self, db: Session):
        self.db = db

    # ---------- 2.9 查重 ----------
    def check(
        self,
        profile_id: Optional[str] = None,
        phone: Optional[str] = None,
        name: Optional[str] = None,
        latest_company: Optional[str] = None,
    ) -> dict:
        if not profile_id and not (phone or name):
            raise AppException(
                status_code=400, detail="需提供 profileId 或 phone/name", code="40000"
            )

        if profile_id:
            p = (
                self.db.query(TalentProfile)
                .filter(TalentProfile.id == int(profile_id), TalentProfile.deleted_at.is_(None))
                .first()
            )
            if not p:
                raise AppException(status_code=404, detail="档案不存在", code="40401")
            phone, name, latest_company = p.phone, p.name, p.latest_company

        base = self.db.query(TalentProfile).filter(
            TalentProfile.deleted_at.is_(None),
            TalentProfile.status != "merged",
        )
        if profile_id:
            base = base.filter(TalentProfile.id != int(profile_id))

        # ---- 强通道：手机号 / 邮箱 ----
        if phone:
            hits = base.filter(
                or_(TalentProfile.phone == phone, TalentProfile.email == phone)
            ).all()
            # 排除已被人工标记「非重复」的
            hits = [h for h in hits if not self._marked_not_duplicate(profile_id, h.id)]
            if hits:
                return {
                    "level": "strong",
                    "channel": "phone",
                    "candidates": [
                        {
                            "profileId": str(h.id),
                            "name": h.name,
                            "similarity": 1.0,
                            "reason": "手机号相同",
                        }
                        for h in hits
                    ],
                }

        # ---- 中通道：姓名 + 最近公司 ----
        if name and latest_company:
            hits = base.filter(
                TalentProfile.name == name,
                TalentProfile.latest_company == latest_company,
            ).all()
            hits = [h for h in hits if not self._marked_not_duplicate(profile_id, h.id)]
            if hits:
                return {
                    "level": "medium",
                    "channel": "name_company",
                    "candidates": [
                        {
                            "profileId": str(h.id),
                            "name": h.name,
                            "similarity": 0.85,
                            "reason": "姓名与最近公司相同",
                        }
                        for h in hits
                    ],
                }

        # ---- 弱通道：向量（Milvus 未接入，返回 none 并标注）----
        return {"level": "none", "channel": None, "candidates": []}

    def _marked_not_duplicate(self, a, b) -> bool:
        if not a:
            return False
        return (
            self.db.query(TalentDuplicateLog)
            .filter(
                TalentDuplicateLog.decision == "not_duplicate",
                or_(
                    and_(TalentDuplicateLog.profile_a == int(a),
                         TalentDuplicateLog.profile_b == b),
                    and_(TalentDuplicateLog.profile_a == b,
                         TalentDuplicateLog.profile_b == int(a)),
                ),
            )
            .first()
            is not None
        )

    # ---------- 标记非重复 ----------
    def mark_not_duplicate(self, ctx: PermContext, profile_a: int, profile_b: int) -> dict:
        self.db.add(TalentDuplicateLog(
            profile_a=profile_a, profile_b=profile_b,
            channel="name_company", similarity=None,
            decision="not_duplicate", decided_by=ctx.user_id,
        ))
        self.db.commit()
        return {"ok": True}

    # ---------- 2.10 合并 ----------
    def merge(
        self,
        ctx: PermContext,
        main_id: int,
        merged_id: int,
        field_overrides: Optional[dict] = None,
    ) -> dict:
        if main_id == merged_id:
            raise AppException(status_code=400, detail="不能与自身合并", code="40000")

        main = self.db.query(TalentProfile).get(main_id)
        other = self.db.query(TalentProfile).get(merged_id)
        if not main or not other:
            raise AppException(status_code=404, detail="档案不存在", code="40401")
        if other.status == "merged":
            raise AppException(status_code=409, detail="该档案已被合并", code="40900")

        # 字段来源覆盖：{字段名: profileId}
        for field, source_pid in (field_overrides or {}).items():
            src = main if str(source_pid) == str(main_id) else other
            if hasattr(main, field) and getattr(src, field) is not None:
                old = getattr(main, field)
                new = getattr(src, field)
                if str(old) != str(new):
                    setattr(main, field, new)
                    self.db.add(TalentChangeLog(
                        profile_id=main_id, field_name=field,
                        old_value=None if old is None else str(old),
                        new_value=str(new), source="manual", changed_by=ctx.user_id,
                    ))

        # 子表迁移：工作经历 / 教育 / 技能 / 标签
        for model in (TalentWorkExp, TalentEdu, TalentSkill):
            self.db.query(model).filter(
                model.profile_id == merged_id, model.deleted_at.is_(None)
            ).update({"profile_id": main_id}, synchronize_session=False)

        # 标签：主档案已有则丢弃重复项，避免违反 uq_ttr
        main_tag_ids = {
            r[0] for r in self.db.query(TalentTagRel.tag_id)
            .filter(TalentTagRel.profile_id == main_id).all()
        }
        other_rels = self.db.query(TalentTagRel).filter(
            TalentTagRel.profile_id == merged_id
        ).all()
        for rel in other_rels:
            if rel.tag_id in main_tag_ids:
                self.db.delete(rel)
            else:
                rel.profile_id = main_id

        # 旧档案标记
        now = datetime.now()
        other.status = "merged"
        other.merged_into = main_id
        other.merged_at = now
        main.version = main.version + 1

        self.db.add(TalentDuplicateLog(
            profile_a=main_id, profile_b=merged_id,
            channel="phone", similarity=Decimal("1.000"),
            decision="merge", decided_by=ctx.user_id,
        ))
        self.db.commit()

        return {
            "mainProfileId": str(main_id),
            "undoDeadline": (now + timedelta(hours=UNDO_WINDOW_HOURS)).isoformat() + "+08:00",
        }

    # ---------- 2.11 撤销合并 ----------
    def undo(self, ctx: PermContext, main_id: int) -> dict:
        main = self.db.query(TalentProfile).get(main_id)
        if not main:
            raise AppException(status_code=404, detail="档案不存在", code="40401")

        merged = (
            self.db.query(TalentProfile)
            .filter(TalentProfile.merged_into == main_id, TalentProfile.status == "merged")
            .order_by(TalentProfile.merged_at.desc())
            .first()
        )
        if not merged:
            raise AppException(status_code=404, detail="没有可撤销的合并记录", code="40401")

        if merged.merged_at and datetime.now() - merged.merged_at > timedelta(hours=UNDO_WINDOW_HOURS):
            raise AppException(
                status_code=409, detail="超过 24 小时，不可撤销", code="40900"
            )

        merged.status = "active"
        merged.merged_into = None
        merged.merged_at = None
        main.version = main.version + 1

        self.db.add(TalentDuplicateLog(
            profile_a=main_id, profile_b=merged.id,
            channel="phone", similarity=None,
            decision="keep_both", decided_by=ctx.user_id,
        ))
        self.db.commit()

        return {"restored": True}
