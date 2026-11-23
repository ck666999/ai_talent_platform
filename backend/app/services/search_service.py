"""
全局搜索 - M8.3，接口契约 75

三条铁律：
    1. **三类各走各的权限过滤，且过滤条件写进 SQL**（不是先全查再过滤）。
       档案按部门+主体类型、制度按三档身份、岗位按部门——三套模型不一样，
       统一过滤必然漏掉某一类（M8.3-附）。
    2. **不搜简历正文**，只搜结构化字段（姓名、公司、岗位、技能）。
       全文检索由 M2 档案检索承担，这里搜正文会命中几十份无关项目描述。
    3. **结果分组固定额度**：人 10 / 制度 5 / 岗位 5，超出只给 hasMore，
       不做跨类混排——用户点"人"是为了找人，不是看一个综合排行榜。
"""
from typing import Optional

from sqlalchemy import false, or_
from sqlalchemy.orm import Session

from app.core.permission_context import PermContext, apply_scope
from app.models.kb_document import KbDocument
from app.models.position_model import PositionModel
from app.models.sys_dept import SysDept
from app.models.talent_profile import TalentProfile
from app.models.talent_skill import TalentSkill
from app.utils.masking import mask_phone

PERSON_LIMIT = 10
DOC_LIMIT = 5
POSITION_LIMIT = 5


def _like(kw: str) -> str:
    # 转义 LIKE 通配符，否则搜 "100%" 会变成全表扫描式匹配
    esc = kw.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{esc}%"


class SearchService:
    def __init__(self, db: Session):
        self.db = db

    def search(self, ctx: PermContext, q: str, types: Optional[str] = None) -> dict:
        kw = (q or "").strip()
        if not kw:
            return {"query": kw, "groups": [], "total": 0}

        want = [t.strip() for t in (types or "person,doc,position").split(",") if t.strip()]
        groups = []
        total = 0

        if "person" in want:
            items, more = self._search_person(ctx, kw)
            groups.append({"type": "person", "typeName": "人", "total": len(items),
                           "hasMore": more, "list": items})
            total += len(items)
        if "doc" in want:
            items, more = self._search_doc(ctx, kw)
            groups.append({"type": "doc", "typeName": "制度", "total": len(items),
                           "hasMore": more, "list": items})
            total += len(items)
        if "position" in want:
            items, more = self._search_position(ctx, kw)
            groups.append({"type": "position", "typeName": "岗位", "total": len(items),
                           "hasMore": more, "list": items})
            total += len(items)

        return {"query": kw, "groups": groups, "total": total,
                "note": "只搜索结构化字段，不搜简历正文；正文检索请用档案检索"}

    # ---------- 人 ----------
    def _search_person(self, ctx: PermContext, kw: str):
        if not ctx.has_perm("talent:read"):
            return [], False

        pattern = _like(kw)
        # 技能命中：用 exists 子查询而不是 join，避免一人多技能导致结果重复
        skill_hit = (
            self.db.query(TalentSkill.id)
            .filter(TalentSkill.profile_id == TalentProfile.id,
                    TalentSkill.skill_name.like(pattern, escape="\\"),
                    TalentSkill.deleted_at.is_(None))
            .exists()
        )
        q = (
            self.db.query(TalentProfile)
            .filter(
                TalentProfile.deleted_at.is_(None),
                TalentProfile.subject_type.in_(ctx.subject_types or ["employee", "candidate"]),
                or_(
                    TalentProfile.name.like(pattern, escape="\\"),
                    TalentProfile.latest_company.like(pattern, escape="\\"),
                    TalentProfile.latest_position.like(pattern, escape="\\"),
                    TalentProfile.expect_position.like(pattern, escape="\\"),
                    skill_hit,
                ),
            )
        )
        # 行级权限进 SQL：dept/self 条件不在这里加，后面就再也补不上
        q = apply_scope(q, TalentProfile, ctx)

        rows = q.order_by(TalentProfile.updated_at.desc()).limit(PERSON_LIMIT + 1).all()
        more = len(rows) > PERSON_LIMIT
        rows = rows[:PERSON_LIMIT]

        dept_ids = {r.dept_id for r in rows if r.dept_id}
        dept_map = {}
        if dept_ids:
            dept_map = {d.id: d.name for d in self.db.query(SysDept).filter(SysDept.id.in_(dept_ids)).all()}

        items = []
        for p in rows:
            own = ctx.profile_id is not None and int(p.id) == ctx.profile_id
            item = {
                "type": "person",
                "id": str(p.id),
                "title": p.name,
                "subtitle": " · ".join(x for x in (p.latest_company, p.latest_position) if x) or "—",
                "extra": {
                    "status": p.status,
                    "subjectType": p.subject_type,
                    "deptName": dept_map.get(p.dept_id),
                    "highestEdu": p.highest_edu,
                },
                "url": "/talent/me" if own else f"/talent/{p.id}",
            }
            # 手机号：本人或有 L2 明文权限才给明文，其余只给打码值
            if own or ctx.can_see_l2_plain():
                item["extra"]["phone"] = p.phone
            else:
                item["extra"]["phoneMasked"] = mask_phone(p.phone)
            items.append(item)
        return items, more

    # ---------- 制度 ----------
    def _search_doc(self, ctx: PermContext, kw: str):
        """三档：公开/内部=全体登录可见；受限=仅系统管理员 + HR 负责人（M3.2）"""
        levels = ["public", "internal"]
        if ctx.is_admin or ctx.is_hr_lead:
            levels.append("restricted")

        q = self.db.query(KbDocument).filter(
            KbDocument.deleted_at.is_(None),
            KbDocument.status == "active",
            KbDocument.access_level.in_(levels),
        )
        rows = (
            q.filter(KbDocument.title.like(_like(kw), escape="\\"))
            .order_by(KbDocument.updated_at.desc())
            .limit(DOC_LIMIT + 1)
            .all()
        )
        more = len(rows) > DOC_LIMIT
        rows = rows[:DOC_LIMIT]
        return [
            {
                "type": "doc",
                "id": str(d.id),
                "title": d.title,
                "subtitle": d.category,
                "extra": {"accessLevel": d.access_level},
                "url": f"/kb/docs/{d.id}",
            }
            for d in rows
        ], more

    # ---------- 岗位 ----------
    def _search_position(self, ctx: PermContext, kw: str):
        if not ctx.has_perm("position:read"):
            return [], False

        pattern = _like(kw)
        q = self.db.query(PositionModel).filter(
            PositionModel.deleted_at.is_(None),
            or_(
                PositionModel.name.like(pattern, escape="\\"),
                PositionModel.category.like(pattern, escape="\\"),
            ),
        )
        # 员工/候选人只看已发布；管理角色看全部（与 M6 岗位列表口径一致）
        if ctx.is_employee_only:
            q = q.filter(PositionModel.status == "published")
        # 岗位按部门：all 全量，dept 本部门 + 未归属部门的通用岗位
        if ctx.scope_type == "dept":
            if not ctx.dept_id:
                q = q.filter(false())
            else:
                q = q.filter(or_(PositionModel.dept_id == ctx.dept_id,
                                 PositionModel.dept_id.is_(None)))
        elif ctx.scope_type == "self":
            q = q.filter(PositionModel.status == "published")

        rows = q.order_by(PositionModel.updated_at.desc()).limit(POSITION_LIMIT + 1).all()
        more = len(rows) > POSITION_LIMIT
        rows = rows[:POSITION_LIMIT]

        dept_ids = {r.dept_id for r in rows if r.dept_id}
        dept_map = {}
        if dept_ids:
            dept_map = {d.id: d.name for d in self.db.query(SysDept).filter(SysDept.id.in_(dept_ids)).all()}

        return [
            {
                "type": "position",
                "id": str(p.id),
                "title": p.name,
                "subtitle": " · ".join(x for x in (dept_map.get(p.dept_id), p.level, p.category) if x),
                "extra": {"status": p.status},
                "url": f"/positions/{p.id}",
            }
            for p in rows
        ], more
