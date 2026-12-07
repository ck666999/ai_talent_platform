"""白名单工具实现：权限在工具内部再次执行，结果只返回必要字段。"""
from sqlalchemy import or_
from app.agent.tool_registry import ToolSpec, _object, register
from app.core.permission_context import apply_scope
from app.models.position_model import PositionModel
from app.models.talent_profile import TalentProfile
from app.models.talent_skill import TalentSkill


def _like(value: str) -> str:
    return "%" + value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def search_talent(db, ctx, keyword: str = "", skill: str = ""):
    if not ctx.has_perm("talent:read"):
        raise PermissionError("无人才档案查询权限")
    q = db.query(TalentProfile).filter(TalentProfile.deleted_at.is_(None),
        TalentProfile.status.in_(["active", "incomplete"]),
        TalentProfile.subject_type.in_(ctx.subject_types or ["employee", "candidate"]))
    if keyword:
        q = q.filter(TalentProfile.name.like(_like(keyword), escape="\\"))
    if skill:
        hit = db.query(TalentSkill.id).filter(TalentSkill.profile_id == TalentProfile.id,
            TalentSkill.deleted_at.is_(None), TalentSkill.skill_name.like(_like(skill), escape="\\")).exists()
        q = q.filter(hit)
    rows = apply_scope(q, TalentProfile, ctx).limit(20).all()
    return [{"id": p.id, "name": p.name, "deptId": p.dept_id, "status": p.status,
             "latestPosition": p.latest_position, "workYears": float(p.work_years or 0)} for p in rows]


def get_profile(db, ctx, profile_id: int):
    if not ctx.has_perm("talent:read"):
        raise PermissionError("无人才档案查询权限")
    p = apply_scope(db.query(TalentProfile).filter(TalentProfile.id == profile_id,
        TalentProfile.deleted_at.is_(None)), TalentProfile, ctx).first()
    if p is None:
        return None
    # 不回传手机号、身份证、地址、薪资等敏感字段。
    skills = db.query(TalentSkill).filter(TalentSkill.profile_id == p.id,
        TalentSkill.deleted_at.is_(None)).all()
    return {"id": p.id, "name": p.name, "subjectType": p.subject_type, "deptId": p.dept_id,
            "status": p.status, "highestEdu": p.highest_edu, "major": p.major,
            "workYears": float(p.work_years or 0), "latestCompany": p.latest_company,
            "latestPosition": p.latest_position,
            "skills": [{"name": s.skill_name, "level": s.level} for s in skills]}


def search_position(db, ctx, keyword: str = ""):
    if not ctx.has_perm("position:read"):
        raise PermissionError("无岗位查询权限")
    q = db.query(PositionModel).filter(PositionModel.deleted_at.is_(None),
        PositionModel.status == "published")
    if keyword:
        q = q.filter(PositionModel.name.like(_like(keyword), escape="\\"))
    # 岗位按部门隔离；全量与显式跨部门权限沿用现有口径。
    if ctx.scope_type != "all" and not (ctx.cross_dept and ctx.has_perm("position:read")):
        if ctx.scope_type == "dept" and ctx.dept_id:
            q = q.filter(PositionModel.dept_id == ctx.dept_id)
        elif ctx.scope_type == "self":
            q = q.filter(PositionModel.created_by == ctx.user_id)
        else:
            q = q.filter(PositionModel.id < 0)
    return [{"id": p.id, "name": p.name, "deptId": p.dept_id, "category": p.category,
             "skillPrefs": p.skill_prefs} for p in q.limit(20).all()]


def query_ability(db, ctx, profile_id: int):
    if not ctx.has_perm("ability:read"):
        raise PermissionError("无能力数据查询权限")
    p = apply_scope(db.query(TalentProfile).filter(TalentProfile.id == profile_id,
        TalentProfile.deleted_at.is_(None)), TalentProfile, ctx).first()
    if p is None:
        return None
    from app.models.exam_ability_score import ExamAbilityScore
    rows = db.query(ExamAbilityScore).filter(ExamAbilityScore.profile_id == profile_id).limit(50).all()
    return [{"profileId": profile_id, "dimCode": r.dim_code, "score": float(r.score or 0),
             "weighted": float(r.weighted or 0), "measuredAt": r.measured_at.isoformat()} for r in rows]


def query_training(db, ctx, profile_id: int):
    if not ctx.has_perm("training:read"):
        raise PermissionError("无培训记录查询权限")
    p = apply_scope(db.query(TalentProfile).filter(TalentProfile.id == profile_id,
        TalentProfile.deleted_at.is_(None)), TalentProfile, ctx).first()
    if p is None:
        return None
    from app.models.training_record import TrainingRecord
    rows = db.query(TrainingRecord).filter(TrainingRecord.profile_id == profile_id).limit(50).all()
    return [{"id": r.id, "name": r.name, "dimCode": r.dim_code, "status": r.status,
             "startDate": r.start_date.isoformat() if r.start_date else None} for r in rows]


def query_knowledge(db, ctx, question: str):
    if not ctx.has_perm("kb:read"):
        raise PermissionError("无知识库查询权限")
    from app.services.kb_service import KbService
    result = KbService(db).ask(ctx, question)
    return {"answer": result.get("answer"), "hit": result.get("hit"),
            "citations": result.get("citations", []), "answerMode": result.get("answerMode")}


def query_graph(db, ctx, keyword: str):
    if not ctx.has_perm("graph:read"):
        raise PermissionError("无图谱查询权限")
    from app.services.graph_query_service import GraphQueryService
    return GraphQueryService(db).search(ctx, keyword)


SPECS = [
    ToolSpec("search_talent", "talent:read", "按姓名或技能搜索有权查看的人才", _object({"keyword": {"type": "string"}, "skill": {"type": "string"}}, []), search_talent),
    ToolSpec("get_profile", "talent:read", "查询单个档案的脱敏摘要", _object({"profile_id": {"type": "integer"}}, ["profile_id"]), get_profile),
    ToolSpec("search_position", "position:read", "搜索已发布岗位", _object({"keyword": {"type": "string"}}, []), search_position),
    ToolSpec("query_ability", "ability:read", "查询档案能力分", _object({"profile_id": {"type": "integer"}}, ["profile_id"]), query_ability),
    ToolSpec("query_training", "training:read", "查询档案培训记录", _object({"profile_id": {"type": "integer"}}, ["profile_id"]), query_training),
    ToolSpec("query_knowledge", "kb:read", "查询制度并返回引用", _object({"question": {"type": "string"}}, ["question"]), query_knowledge),
    ToolSpec("query_graph", "graph:read", "查询权限范围内的实体关系", _object({"keyword": {"type": "string"}}, ["keyword"]), query_graph),
]
for _spec in SPECS:
    register(_spec)
