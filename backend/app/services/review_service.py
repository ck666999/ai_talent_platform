"""
复核与评级 - 接口清单 51/52/53/54，M5.2 / M5.5

评分链路：
    答卷 → 维度得分率（Σ得分/Σ满分）→ 维度分（0–5）
         → 类别加权总分（百分制）→ S/A/B/C/D 系统评级
         → 人工确认 → 确认评级（M6 只读这个）

关键约束：
    - 主观题必须人工复核才生成评级；超 48h 未复核在列表标红（不进统计）
    - 系统评级与确认评级双轨，M6/M4 只读 final_grade（M5.5）
"""
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.permission_context import PermContext
from app.exceptions import AppException
from app.models.exam_answer import ExamAnswer
from app.models.exam_ability_score import ExamAbilityScore
from app.models.exam_paper import ExamPaper
from app.models.exam_question import ExamQuestion
from app.models.exam_rating import ExamRating
from app.models.exam_review import ExamReview
from app.models.exam_task import ExamTask
from app.models.talent_profile import TalentProfile
from app.services.ability_service import DIM_NAMES

# 类别权重（M5.5：按岗位类别可配；此处为预置值）
CATEGORY_WEIGHTS = {
    "tech": {"knowledge": 35, "analysis": 25, "communication": 15, "experience": 15, "potential": 10},
    "sales": {"communication": 35, "knowledge": 15, "analysis": 20, "experience": 20, "potential": 10},
    "function": {"knowledge": 25, "analysis": 25, "communication": 20, "experience": 20, "potential": 10},
    "management": {"knowledge": 20, "analysis": 25, "communication": 20, "experience": 15,
                   "potential": 10, "management": 10},
}
REVIEW_OVERDUE_HOURS = 48

GRADE_BANDS = [(90, "S"), (80, "A"), (70, "B"), (60, "C"), (0, "D")]


def score_to_grade(score: float) -> str:
    for lower, g in GRADE_BANDS:
        if score >= lower:
            return g
    return "D"


class ReviewService:
    def __init__(self, db: Session):
        self.db = db

    # ---------- 51 待复核 ----------
    def pending_list(self, ctx: PermContext, page: int, page_size: int,
                     only_overdue: bool = False) -> dict:
        q = (
            self.db.query(ExamTask, TalentProfile)
            .join(TalentProfile, TalentProfile.id == ExamTask.profile_id)
            .filter(ExamTask.status == "reviewing")
        )
        # 行级：HR 专员只看本部门
        if ctx.scope_type != "all" and ctx.dept_id:
            q = q.filter(TalentProfile.dept_id == ctx.dept_id)

        rows = q.order_by(ExamTask.submitted_at.asc()).all()
        now = datetime.now()

        items = []
        for task, prof in rows:
            overdue_h = 0
            if task.submitted_at:
                # 刚提交时 now-submitted 可能为负（微秒级），取 0 避免显示 -1 小时
                overdue_h = max(0, int((now - task.submitted_at).total_seconds() // 3600))
            is_overdue = overdue_h > REVIEW_OVERDUE_HOURS
            if only_overdue and not is_overdue:
                continue

            answers = self.db.query(ExamAnswer).filter(ExamAnswer.task_id == task.id).all()
            subj = [a for a in answers if not a.auto_scored]
            draft = sum(float(a.ai_draft_score or 0) for a in subj)

            items.append({
                "taskId": str(task.id),
                "profileId": str(task.profile_id),
                "name": prof.name,
                "batchName": task.batch_name,
                "submittedAt": task.submitted_at.isoformat() + "+08:00" if task.submitted_at else None,
                "reviewWaitHours": overdue_h,
                "overdue": is_overdue,
                "subjectiveCount": len(subj),
                "aiDraftScore": round(draft, 2),
                "switchCount": task.switch_count,
            })

        total = len(items)
        start = (page - 1) * page_size
        return {
            "list": items[start:start + page_size],
            "total": total,
            "page": page,
            "pageSize": page_size,
            "overdueCount": sum(1 for i in items if i["overdue"]),
        }

    # ---------- 52 提交复核 ----------
    def submit_review(self, ctx: PermContext, task_id: int, payload) -> dict:
        task = self.db.query(ExamTask).get(task_id)
        if not task:
            raise AppException(status_code=404, detail="测评任务不存在", code="40401")
        if task.status != "reviewing":
            raise AppException(
                status_code=400, detail=f"当前状态 {task.status} 不可复核", code="40000"
            )

        answers = {
            a.question_id: a
            for a in self.db.query(ExamAnswer).filter(ExamAnswer.task_id == task_id).all()
        }
        questions = {
            q.id: q
            for q in self.db.query(ExamQuestion).filter(
                ExamQuestion.id.in_(list(answers.keys()))
            ).all()
        }

        override = False
        for item in payload.scores:
            qid = int(item.questionId)
            a = answers.get(qid)
            q = questions.get(qid)
            if not a or not q:
                continue
            if q.qtype == "subjective":
                full = float(q.score or 0)
                if item.score > full:
                    raise AppException(
                        status_code=400,
                        detail=f"题目 {qid} 得分超过满分 {full}",
                        code="40000",
                    )
                # 与 AI 初评差异超过 20% 视为覆盖
                if a.ai_draft_score is not None and abs(float(a.ai_draft_score) - item.score) > full * 0.2:
                    override = True
                a.score = Decimal(str(item.score))
                if item.reason:
                    a.ai_evidence = {**(a.ai_evidence or {}), "reviewNote": item.reason}

        # 未给分的主观题按 0 处理会导致误伤——这里要求全部给分
        missing = [
            str(qid) for qid, a in answers.items()
            if not a.auto_scored and a.score is None
        ]
        if missing:
            raise AppException(
                status_code=400,
                detail=f"以下主观题尚未给分：{','.join(missing)}",
                code="40000",
            )

        self.db.add(ExamReview(
            task_id=task_id,
            reviewer_id=ctx.user_id,
            score=Decimal("0"),   # finalize 后回填
            reason=payload.reason,
            override_ai=1 if override else 0,
        ))
        self.db.flush()

        result = self.finalize_scoring(task)

        # 回填复核总分
        review = (
            self.db.query(ExamReview)
            .filter(ExamReview.task_id == task_id)
            .order_by(ExamReview.id.desc()).first()
        )
        if review:
            review.score = Decimal(str(result["totalScore"]))
            self.db.commit()

        return {"taskId": str(task_id), "status": task.status, **result}

    # ---------- 评分定稿（内部）----------
    def finalize_scoring(self, task: ExamTask) -> dict:
        answers = self.db.query(ExamAnswer).filter(ExamAnswer.task_id == task.id).all()
        if not answers:
            raise AppException(status_code=400, detail="答卷为空，无法评分", code="40000")

        qids = [a.question_id for a in answers]
        questions = {
            q.id: q for q in self.db.query(ExamQuestion).filter(ExamQuestion.id.in_(qids)).all()
        }

        # 按维度汇总得分率
        dim_got: dict = {}
        dim_full: dict = {}
        total_got = Decimal("0")
        total_full = Decimal("0")

        for a in answers:
            q = questions.get(a.question_id)
            if not q:
                continue
            full = Decimal(str(q.score or 0))
            got = Decimal(str(a.score if a.score is not None else 0))
            total_got += got
            total_full += full

            dim = q.dim_code
            if not dim:
                continue
            dim_got[dim] = dim_got.get(dim, Decimal("0")) + got
            dim_full[dim] = dim_full.get(dim, Decimal("0")) + full

        # 维度分 0–5
        ability = {}
        for dim in dim_full:
            if dim_full[dim] > 0:
                ratio = dim_got[dim] / dim_full[dim]
                ability[dim] = round(float(ratio) * 5, 2)

        # 类别加权总分
        paper = self.db.query(ExamPaper).get(task.paper_id)
        weights = CATEGORY_WEIGHTS.get(paper.category if paper else "tech", CATEGORY_WEIGHTS["tech"])

        num = Decimal("0")
        den = Decimal("0")
        for dim, sc in ability.items():
            w = Decimal(str(weights.get(dim, 0)))
            if w <= 0:
                continue
            num += Decimal(str(sc)) / Decimal("5") * 100 * w
            den += w

        if den > 0:
            total_score = round(float(num / den), 2)
        else:
            # 题目都没配维度 → 退化为卷面得分率
            total_score = round(float(total_got / total_full * 100), 2) if total_full > 0 else 0.0

        sys_grade = score_to_grade(total_score)
        today = datetime.now().date()

        # 写能力分（同任务重算要覆盖）
        self.db.query(ExamAbilityScore).filter(
            ExamAbilityScore.exam_task_id == task.id
        ).delete(synchronize_session=False)

        for dim, sc in ability.items():
            self.db.add(ExamAbilityScore(
                exam_task_id=task.id,
                profile_id=task.profile_id,
                dim_code=dim,
                score=Decimal(str(sc)),
                weighted=Decimal(str(round(sc / 5 * 100 * float(weights.get(dim, 0)), 2))),
                measured_at=today,
            ))

        # 写评级（一任务一条，uq_er_task）
        rating = (
            self.db.query(ExamRating)
            .filter(ExamRating.exam_task_id == task.id).first()
        )
        if rating:
            rating.sys_grade = sys_grade
            rating.total_score = Decimal(str(total_score))
        else:
            rating = ExamRating(
                exam_task_id=task.id,
                profile_id=task.profile_id,
                sys_grade=sys_grade,
                total_score=Decimal(str(total_score)),
            )
            self.db.add(rating)

        task.status = "scored"
        self.db.commit()
        self.db.refresh(rating)

        return {
            "ratingId": str(rating.id),
            "totalScore": total_score,
            "sysGrade": sys_grade,
            "abilityScores": ability,
            "note": "系统评级仅供参考，需人工确认后生效（M5.5）",
        }

    # ---------- 51-附 复核详情（打分需要看到题目与 AI 初评） ----------
    def review_detail(self, ctx: PermContext, task_id: int) -> dict:
        task = self.db.query(ExamTask).get(task_id)
        if not task:
            raise AppException(status_code=404, detail="测评任务不存在", code="40401")
        prof = self.db.query(TalentProfile).get(task.profile_id)
        if ctx.scope_type != "all" and ctx.dept_id and prof and prof.dept_id != ctx.dept_id:
            raise AppException(status_code=404, detail="测评任务不存在", code="40401")

        answers = (
            self.db.query(ExamAnswer).filter(ExamAnswer.task_id == task_id).all()
        )
        qids = [a.question_id for a in answers]
        questions = {
            q.id: q
            for q in self.db.query(ExamQuestion).filter(ExamQuestion.id.in_(qids)).all()
        } if qids else {}

        objective = sum(float(a.score or 0) for a in answers if a.auto_scored)
        subjective = []
        for a in answers:
            q = questions.get(a.question_id)
            if not q or q.qtype != "subjective":
                continue
            subjective.append({
                "questionId": str(a.question_id),
                "stem": q.stem,
                "fullScore": float(q.score or 0),
                "answer": a.answer,
                "aiDraftScore": float(a.ai_draft_score) if a.ai_draft_score is not None else None,
                "aiEvidence": a.ai_evidence,
                "reviewScore": float(a.score) if a.score is not None and not a.auto_scored else None,
            })

        return {
            "taskId": str(task.id),
            "taskNo": f"ET{task.id:06d}",
            "profileName": prof.name if prof else None,
            "batchName": task.batch_name,
            "status": task.status,
            "objectiveScore": round(objective, 2),
            "subjectiveCount": len(subjective),
            "subjectiveQuestions": subjective,
        }

    # ---------- 53 确认评级 ----------
    def confirm_rating(self, ctx: PermContext, rating_id: int, payload) -> dict:
        rating = self.db.query(ExamRating).get(rating_id)
        if not rating:
            raise AppException(status_code=404, detail="评级不存在", code="40401")

        grade = payload.grade or rating.sys_grade
        if grade not in ("S", "A", "B", "C", "D"):
            raise AppException(status_code=400, detail="grade 仅支持 S/A/B/C/D", code="40000")

        # 与系统评级不同必须填理由（M5.5 留痕）
        if grade != rating.sys_grade and not payload.reason:
            raise AppException(
                status_code=400,
                detail="确认评级与系统评级不同时必须填写 reason",
                code="40000",
            )

        rating.final_grade = grade
        rating.confirmed_by = ctx.user_id
        rating.confirmed_at = datetime.now()
        rating.confirm_reason = payload.reason

        task = self.db.query(ExamTask).get(rating.exam_task_id)
        if task:
            task.status = "confirmed"

        self.db.commit()
        return {
            "id": str(rating.id),
            "sysGrade": rating.sys_grade,
            "finalGrade": rating.final_grade,
            "confirmedAt": rating.confirmed_at.isoformat() + "+08:00",
        }

    # ---------- 54 评级列表 ----------
    def list_ratings(self, ctx: PermContext, page: int, page_size: int,
                     grade: Optional[str] = None, batch_name: Optional[str] = None) -> dict:
        q = (
            self.db.query(ExamRating, TalentProfile, ExamTask)
            .join(TalentProfile, TalentProfile.id == ExamRating.profile_id)
            .join(ExamTask, ExamTask.id == ExamRating.exam_task_id)
        )
        if ctx.scope_type != "all" and ctx.dept_id:
            q = q.filter(TalentProfile.dept_id == ctx.dept_id)
        if grade:
            q = q.filter(ExamRating.final_grade == grade)
        if batch_name:
            q = q.filter(ExamTask.batch_name == batch_name)

        total = q.count()
        rows = (
            q.order_by(ExamRating.created_at.desc())
            .offset((page - 1) * page_size).limit(page_size).all()
        )

        return {
            "list": [
                {
                    "id": str(r.id),
                    "profileId": str(r.profile_id),
                    "name": p.name,
                    "deptId": str(p.dept_id) if p.dept_id else None,
                    "batchName": t.batch_name,
                    # 双轨：系统评级与确认评级都返回，前端需区分展示
                    "sysGrade": r.sys_grade,
                    "finalGrade": r.final_grade,
                    "confirmed": r.final_grade is not None,
                    "totalScore": float(r.total_score) if r.total_score is not None else None,
                    "measuredAt": t.submitted_at.isoformat() + "+08:00" if t.submitted_at else None,
                }
                for r, p, t in rows
            ],
            "total": total,
            "page": page,
            "pageSize": page_size,
        }
