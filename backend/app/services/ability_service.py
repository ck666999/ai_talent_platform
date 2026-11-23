"""
能力分 - 对应 schema.sql exam_ability_score（M5 产出，M6 消费）

M6 只读这张表，不自己估测能力（M6.4 决议：不用画像标签推断能力分）。
人可能有多次测评，按 dim 取「最近一次」。
"""
from typing import Optional
from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.exam_ability_score import ExamAbilityScore

# 六维（M5.4）：管理能力仅管理类岗位使用
DIM_NAMES = {
    "knowledge": "专业知识",
    "analysis": "分析思维",
    "communication": "沟通表达",
    "experience": "经验匹配",
    "potential": "学习潜力",
    "management": "管理能力",
}
ABILITY_DIMS = list(DIM_NAMES.keys())


def latest_ability(db: Session, profile_id: int) -> tuple[dict, Optional[date]]:
    """
    返回 ({dim_code: score}, 最近测评日期)。
    无数据返回 ({}, None)——调用方必须按"无数据"处理，不得补默认值。
    """
    rows = (
        db.query(ExamAbilityScore.dim_code, ExamAbilityScore.score, ExamAbilityScore.measured_at)
        .filter(ExamAbilityScore.profile_id == profile_id)
        .order_by(ExamAbilityScore.measured_at.desc(), ExamAbilityScore.id.desc())
        .all()
    )
    scores: dict = {}
    measured: Optional[date] = None
    for dim, score, at in rows:
        if dim in scores:
            continue  # 已取到更近的一条
        scores[dim] = float(score)
        if measured is None or (at and at > measured):
            measured = at
    return scores, measured


def latest_rating(db: Session, profile_id: int):
    """最近一次确认评级（M5.5：M6 只引用确认评级，不引用系统评级）"""
    from app.models.exam_rating import ExamRating
    row = (
        db.query(ExamRating)
        .filter(ExamRating.profile_id == profile_id)
        .order_by(ExamRating.confirmed_at.desc(), ExamRating.id.desc())
        .first()
    )
    if not row:
        return None
    return {
        "grade": row.final_grade or row.sys_grade,
        "confirmed": row.final_grade is not None,
        "measuredAt": row.confirmed_at.date().isoformat() if row.confirmed_at else None,
    }
