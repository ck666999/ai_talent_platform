"""
标签服务 - M2 D3.1 / D3.2 / D3.3
对应接口契约 2.13 / 2.15 / 2.16

来源优先级（M2 D3.2）：manual(锁定) > rule > model
人工修正后 locked=1，自动重算绝不覆盖。
"""
import re
from decimal import Decimal
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.permission_context import PermContext
from app.exceptions import AppException
from app.models.talent_tag import TalentTag
from app.models.talent_tag_category import TalentTagCategory
from app.models.talent_tag_rel import TalentTagRel

# 支持的比较运算符：>=, <=, ==, !=, >, <
_EXPR = re.compile(r"^\s*(\w+)\s*(>=|<=|==|!=|>|<)\s*(.+?)\s*$")


def _eval_rule(expr: str, profile) -> bool:
    """
    极简规则求值：只支持 `field op value` 与 and 组合，不用 eval。
    支持示例：work_years>=5 / industry=='互联网' / work_years>=3 and industry=='互联网'
    """
    if not expr:
        return False
    for part in re.split(r"\s+and\s+", expr, flags=re.I):
        m = _EXPR.match(part)
        if not m:
            return False
        field, op, raw = m.group(1), m.group(2), m.group(3).strip()
        actual = getattr(profile, field, None)
        if actual is None:
            return False

        # 去引号
        val = raw.strip().strip("'").strip('"')

        try:
            if isinstance(actual, (int, float, Decimal)):
                left, right = Decimal(str(actual)), Decimal(str(val))
            else:
                left, right = str(actual), val
        except Exception:
            return False

        ok = {
            ">=": left >= right, "<=": left <= right,
            ">": left > right, "<": left < right,
            "==": left == right, "!=": left != right,
        }.get(op, False)
        if not ok:
            return False
    return True


class TagService:
    def __init__(self, db: Session):
        self.db = db

    # ---------- 2.15 标签树 ----------
    def get_tag_tree(self, category_code: Optional[str] = None) -> list:
        cq = self.db.query(TalentTagCategory).order_by(TalentTagCategory.sort_no.asc())
        if category_code:
            cq = cq.filter(TalentTagCategory.code == category_code)
        categories = cq.all()

        # usageCount 一次性聚合，避免 N+1
        usage_rows = (
            self.db.query(TalentTagRel.tag_id, func.count(TalentTagRel.id))
            .group_by(TalentTagRel.tag_id).all()
        )
        usage = {r[0]: r[1] for r in usage_rows}

        out = []
        for c in categories:
            tags = (
                self.db.query(TalentTag)
                .filter(TalentTag.category_id == c.id)
                .order_by(TalentTag.sort_no.asc(), TalentTag.id.asc())
                .all()
            )
            out.append({
                "code": c.code,
                "name": c.name,
                "tags": [
                    {
                        "code": t.code,
                        "name": t.name,
                        "enabled": bool(t.enabled),
                        "usageCount": usage.get(t.id, 0),
                        "ruleExpr": t.rule_expr,
                    }
                    for t in tags
                ],
            })
        return out

    # ---------- 2.16 新增标签 ----------
    def create_tag(self, category_code: str, code: str, name: str,
                   rule_expr: Optional[str]) -> int:
        cat = (
            self.db.query(TalentTagCategory)
            .filter(TalentTagCategory.code == category_code).first()
        )
        if not cat:
            raise AppException(status_code=400, detail="标签类目不存在", code="40000")

        if self.db.query(TalentTag).filter(TalentTag.code == code).first():
            raise AppException(status_code=409, detail="标签 code 已存在", code="40900")

        tag = TalentTag(
            category_id=cat.id, code=code, name=name,
            rule_expr=rule_expr, enabled=1,
        )
        self.db.add(tag)
        self.db.commit()
        self.db.refresh(tag)
        # 说明：新增标签只对新解析档案生效，存量不自动重算（M2 D3.1）
        return int(tag.id)

    # ---------- 档案标签查询 ----------
    def get_profile_tags(self, profile_id: int) -> list:
        rows = (
            self.db.query(TalentTag, TalentTagRel)
            .join(TalentTagRel, TalentTagRel.tag_id == TalentTag.id)
            .filter(TalentTagRel.profile_id == profile_id)
            .all()
        )
        return [
            {
                "code": t.code,
                "name": t.name,
                "category": None,
                "source": r.source,
                "confidence": float(r.confidence) if r.confidence is not None else None,
                "locked": bool(r.locked),
            }
            for t, r in rows
        ]

    # ---------- 2.13 人工调整标签 ----------
    def adjust_tags(self, ctx: PermContext, profile_id: int, payload) -> list:
        for item in payload.add:
            tag = self.db.query(TalentTag).filter(TalentTag.code == item.tagCode).first()
            if not tag:
                continue
            rel = (
                self.db.query(TalentTagRel)
                .filter(TalentTagRel.profile_id == profile_id,
                        TalentTagRel.tag_id == tag.id)
                .first()
            )
            if rel:
                rel.source = "manual"
                rel.confidence = Decimal(str(item.confidence))
                rel.locked = 1
            else:
                self.db.add(TalentTagRel(
                    profile_id=profile_id, tag_id=tag.id,
                    source="manual",
                    confidence=Decimal(str(item.confidence)),
                    locked=1,
                ))

        for code in payload.remove:
            tag = self.db.query(TalentTag).filter(TalentTag.code == code).first()
            if not tag:
                continue
            rel = (
                self.db.query(TalentTagRel)
                .filter(TalentTagRel.profile_id == profile_id,
                        TalentTagRel.tag_id == tag.id)
                .first()
            )
            if rel:
                # 不移除记录，改为 locked + 负向？——契约要求「移除」，直接删
                self.db.delete(rel)

        self.db.commit()
        return self.get_profile_tags(profile_id)

    # ---------- 规则重算（内部）----------
    def recalc_rules(self, profile, user_id: Optional[int] = None):
        """
        只重算 source=rule 的标签；locked=1 的跳过（人工优先）。
        model 来源不在此重算（需 AI 服务），保留原状。
        """
        tags = (
            self.db.query(TalentTag)
            .filter(TalentTag.enabled == 1, TalentTag.rule_expr.isnot(None))
            .all()
        )
        if not tags:
            return

        locked_ids = {
            r.tag_id for r in self.db.query(TalentTagRel)
            .filter(TalentTagRel.profile_id == profile.id, TalentTagRel.locked == 1).all()
        }

        existing = {
            r.tag_id: r for r in self.db.query(TalentTagRel)
            .filter(TalentTagRel.profile_id == profile.id).all()
        }

        for t in tags:
            if t.id in locked_ids:
                continue
            hit = _eval_rule(t.rule_expr, profile)
            rel = existing.get(t.id)
            if hit and rel is None:
                self.db.add(TalentTagRel(
                    profile_id=profile.id, tag_id=t.id,
                    source="rule", confidence=Decimal("1.000"), locked=0,
                ))
            elif not hit and rel is not None and rel.source == "rule":
                self.db.delete(rel)
