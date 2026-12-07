"""
测评任务服务 - 接口清单 48/49/50，M5.2 / M5.6

关键约定：
    - 一次性答题 token，不登录即可作答（被测评者往往是候选人）
    - 切屏只记录次数，不判无效（M5.6）
    - 客观题自动判分；主观题给 AI 初评分（规则占位），等人工复核
    - 员工主动重测冷却 90 天，HR 指派可用 force 跳过
"""
import re
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from app.core.permission_context import PermContext
from app.exceptions import AppException
from app.models.exam_answer import ExamAnswer
from app.models.exam_paper import ExamPaper
from app.models.exam_question import ExamQuestion
from app.models.exam_task import ExamTask
from app.models.exam_review import ExamReview
from app.models.talent_profile import TalentProfile
from app.services.question_service import QuestionService

OBJECTIVE_TYPES = {"single", "multiple", "judge"}
COOLDOWN_DAYS = 90
LINK_TTL_DAYS = 7


def _norm(v: Optional[str]) -> str:
    """答案标准化：去空白、转大写、多选按字母排序"""
    if v is None:
        return ""
    s = re.sub(r"\s+", "", str(v)).upper()
    if "," in s or "，" in s:
        parts = [p for p in re.split(r"[,，]", s) if p]
        return ",".join(sorted(parts))
    return s


def _judge_obj(qtype: str, std: str, got: str) -> tuple[bool, float]:
    """
    客观题判分，返回 (是否全对, 得分比例)。
    多选漏选给一半（M5.7 边界用例），错选不得分。
    """
    if qtype == "multiple":
        std_set = set(std.split(",")) if std else set()
        got_set = set(got.split(",")) if got else set()
        if not got_set:
            return False, 0.0
        if std_set == got_set:
            return True, 1.0
        if got_set.issubset(std_set):
            return False, 0.5
        return False, 0.0
    ok = std == got
    return ok, 1.0 if ok else 0.0


def _ai_draft_subjective(answer: Optional[str], ref: Optional[str], full: float) -> tuple[float, dict]:
    """
    主观题 AI 初评（规则占位，待 ai-score 接入）。
    仅用于给复核人排序参考，不直接作为最终分（M5.2）。
    """
    text = (answer or "").strip()
    if not text:
        return 0.0, {"reason": "空答案"}
    length = len(text)
    # 与参考答案的关键词重合度（去掉停用词后的 2-gram 近似）
    ref_words = {w for w in re.findall(r"[\u4e00-\u9fa5]{2,4}|[A-Za-z][A-Za-z0-9+#.]{1,}", ref or "")}
    hit = sum(1 for w in ref_words if w in text) if ref_words else 0
    coverage = hit / len(ref_words) if ref_words else 0.5

    # 长度分（80 字以上视为充分展开）
    length_score = min(length / 80, 1.0)
    ratio = 0.6 * coverage + 0.4 * length_score
    score = round(full * ratio, 2)
    return score, {
        "reason": "规则初评（待 ai-score 接入）",
        "length": length,
        "refWordHit": hit,
        "coverage": round(coverage, 3),
    }


class ExamTaskService:
    def __init__(self, db: Session):
        self.db = db

    # ---------- 48 发起 ----------
    def create_tasks(self, ctx: PermContext, payload) -> dict:
        # 解析试卷：传 paperId 用之，否则按类别组卷
        if payload.paperId:
            paper = self.db.query(ExamPaper).get(int(payload.paperId))
            if not paper:
                raise AppException(status_code=404, detail="试卷不存在", code="40401")
        else:
            if not payload.category:
                raise AppException(
                    status_code=400, detail="需提供 paperId 或 category", code="40000"
                )
            gen = QuestionService(self.db).generate_paper(
                ctx,
                type("P", (), {
                    "category": payload.category,
                    "questionCount": payload.questionCount,
                    "name": None,
                    "easyRatio": 0.5,
                    "hardRatio": 0.2,
                    "includeSubjective": True,
                })(),
            )
            paper = self.db.query(ExamPaper).get(int(gen["paperId"]))

        deadline = None
        if payload.deadlineAt:
            try:
                parsed = datetime.fromisoformat(payload.deadlineAt.replace("Z", "+00:00"))
                if parsed.tzinfo is not None:
                    # 带时区（如前端旧版 Date 序列化的 ...T16:00:00.000Z）先换算到系统本地 UTC+8，
                    # 再去掉 tzinfo 存库；否则会直接把 UTC 当时钟时间存下，早 8 小时。
                    parsed = parsed.astimezone(timezone(timedelta(hours=8))).replace(tzinfo=None)
                deadline = parsed
            except ValueError:
                raise AppException(status_code=400, detail="deadlineAt 格式错误", code="40000")

        created, skipped = [], []
        for pid in payload.profileIds:
            prof = self.db.query(TalentProfile).filter(
                TalentProfile.id == int(pid), TalentProfile.deleted_at.is_(None)
            ).first()
            if not prof:
                skipped.append({"profileId": str(pid), "reason": "档案不存在"})
                continue

            # 冷却期（M5.6）：90 天内重复发起需 HR 显式 force
            if not payload.force:
                recent = (
                    self.db.query(ExamTask)
                    .filter(
                        ExamTask.profile_id == prof.id,
                        ExamTask.created_at >= datetime.now() - timedelta(days=COOLDOWN_DAYS),
                        ExamTask.status != "expired",
                    )
                    .first()
                )
                if recent:
                    skipped.append({
                        "profileId": str(prof.id),
                        "reason": f"90 天内已发起过测评（任务 {recent.id}），如需重测请指定 force=true",
                    })
                    continue

            token = secrets.token_urlsafe(32)
            task = ExamTask(
                tenant_id=1,
                paper_id=paper.id,
                profile_id=prof.id,
                batch_name=payload.batchName,
                token=token,
                status="pending",
                deadline_at=deadline,
                created_by=ctx.user_id,
            )
            self.db.add(task)
            self.db.flush()
            created.append({
                "taskId": str(task.id),
                "profileId": str(prof.id),
                "name": prof.name,
                "link": f"/exam/take?token={token}",
            })

        self.db.commit()
        return {
            "paperId": str(paper.id),
            "batchName": payload.batchName,
            "created": created,
            "skipped": skipped,
        }

    # ---------- 49 链接 ----------
    # ---------- 48-附 任务列表 ----------
    def list_tasks(
        self,
        ctx: PermContext,
        page: int = 1,
        page_size: int = 20,
        batch_name: Optional[str] = None,
        status: Optional[str] = None,
    ) -> dict:
        """测评任务列表。

        没有这个接口，前端「发起测评」页永远是空列表——即使任务已经建好。
        """
        q = self.db.query(ExamTask, TalentProfile).outerjoin(
            TalentProfile, TalentProfile.id == ExamTask.profile_id
        )
        if batch_name:
            q = q.filter(ExamTask.batch_name.like(f"%{batch_name}%"))
        if status:
            q = q.filter(ExamTask.status == status)

        total = q.count()
        rows = (
            q.order_by(ExamTask.id.desc())
            .offset((page - 1) * page_size).limit(page_size).all()
        )

        # 评级信息（有则带上，方便列表直接看结果）
        task_ids = [t.id for t, _ in rows]
        rating_map: dict = {}
        if task_ids:
            from app.models.exam_rating import ExamRating
            for r in (
                self.db.query(ExamRating)
                .filter(ExamRating.exam_task_id.in_(task_ids))
                .all()
            ):
                rating_map[r.exam_task_id] = r

        return {
            "list": [
                {
                    "id": str(t.id),
                    "taskNo": f"ET{t.id:06d}",
                    "batchName": t.batch_name,
                    "profileId": str(t.profile_id),
                    "profileName": p.name if p else f"档案 {t.profile_id}",
                    "paperId": str(t.paper_id),
                    "status": t.status,
                    "token": t.token,
                    "score": (
                        float(rating_map[t.id].total_score)
                        if t.id in rating_map and rating_map[t.id].total_score is not None
                        else None
                    ),
                    "grade": (
                        rating_map[t.id].final_grade
                        if t.id in rating_map and rating_map[t.id].final_grade
                        else None
                    ),
                    "createdAt": t.created_at.isoformat() + "+08:00" if t.created_at else None,
                    "deadlineAt": t.deadline_at.isoformat() + "+08:00" if t.deadline_at else None,
                }
                for t, p in rows
            ],
            "total": total,
            "page": page,
            "pageSize": page_size,
        }

    # ---------- 50-附 凭 token 取题（答题页用，不含答案） ----------
    def delete_task(self, task_id: int) -> None:
        """作废测评任务（软删除：status=expired，保留审计与答卷关联）。

        只允许作废未提交的任务（pending/running）——已进入 submitted 及之后
        状态的任务已有答卷/评级，作废会让这些记录变成孤儿。
        """
        task = self.db.query(ExamTask).filter(ExamTask.id == task_id).first()
        if not task:
            raise AppException(status_code=404, detail="测评任务不存在", code="40401")
        if task.status not in ("pending", "running"):
            raise AppException(
                status_code=409,
                detail=f"任务状态为 {task.status}，已提交的任务不能删除",
                code="40900",
            )
        task.status = "expired"
        self.db.commit()

    def get_paper_by_token(self, token: str) -> dict:
        """被测评者打开答题链接时取题目。

        必须剔除答案与解析：答题页是候选人可见的页面，带上 answer 等于送分。
        """
        task = self.db.query(ExamTask).filter(ExamTask.token == token).first()
        if not task:
            raise AppException(status_code=401, detail="链接无效或已失效", code="40104")

        if task.status in ("submitted", "reviewing", "scored", "confirmed"):
            return {
                "status": task.status,
                "submitted": True,
                "questions": [],
                "note": "该答卷已提交，不可重复作答",
            }
        if task.status == "expired":
            return {
                "status": "expired",
                "submitted": True,
                "questions": [],
                "note": "链接已过期，请联系 HR 重新发起",
            }

        paper = self.db.query(ExamPaper).get(task.paper_id)
        if not paper:
            raise AppException(status_code=404, detail="试卷不存在", code="40401")

        ids = [int(x) for x in (paper.question_ids or [])]
        questions = (
            self.db.query(ExamQuestion)
            .filter(ExamQuestion.id.in_(ids), ExamQuestion.deleted_at.is_(None))
            .all()
            if ids else []
        )
        order = {qid: i for i, qid in enumerate(ids)}
        questions.sort(key=lambda q: order.get(q.id, 999))

        from app.models.exam_question_option import ExamQuestionOption
        opts_map: dict = {}
        if questions:
            for o in (
                self.db.query(ExamQuestionOption)
                .filter(ExamQuestionOption.question_id.in_([q.id for q in questions]))
                .all()
            ):
                opts_map.setdefault(o.question_id, []).append(o)

        prof = self.db.query(TalentProfile).get(task.profile_id)

        return {
            "taskId": str(task.id),
            "paperId": str(paper.id),
            "paperName": paper.name,
            "batchName": task.batch_name,
            "profileName": prof.name if prof else None,
            "deadlineAt": task.deadline_at.isoformat() + "+08:00" if task.deadline_at else None,
            "status": task.status,
            "submitted": False,
            "durationLimitSec": None,
            "questions": [
                {
                    "id": str(q.id),
                    "qtype": q.qtype,
                    "stem": q.stem,
                    "score": float(q.score) if q.score is not None else None,
                    "dimCode": q.dim_code,
                    "options": [
                        {"key": o.opt_key, "content": o.content}
                        for o in sorted(opts_map.get(q.id, []), key=lambda x: (x.sort_no or 0, x.opt_key))
                    ],
                }
                for q in questions
            ],
        }

    def get_link(self, task_id: int) -> dict:
        task = self.db.query(ExamTask).get(task_id)
        if not task:
            raise AppException(status_code=404, detail="测评任务不存在", code="40401")
        return {
            "taskId": str(task.id),
            "token": task.token,
            "link": f"/exam/take?token={task.token}",
            "status": task.status,
            "expiresAt": task.deadline_at.isoformat() + "+08:00" if task.deadline_at else None,
            "note": "一次性链接：提交后失效；切屏仅记录不判无效",
        }

    # ---------- 50 提交 ----------
    def submit(self, payload) -> dict:
        task = self.db.query(ExamTask).filter(ExamTask.token == payload.token).first()
        if not task:
            raise AppException(status_code=401, detail="链接无效", code="40104")
        if task.status in ("submitted", "reviewing", "scored", "confirmed"):
            raise AppException(status_code=409, detail="该答卷已提交，不可重复提交", code="40900")
        if task.deadline_at and datetime.now() > task.deadline_at:
            task.status = "expired"
            self.db.commit()
            raise AppException(status_code=409, detail="已超过截止时间", code="40900")

        paper = self.db.query(ExamPaper).get(task.paper_id)
        ids = [int(x) for x in (paper.question_ids or [])]
        questions = {
            q.id: q for q in self.db.query(ExamQuestion).filter(ExamQuestion.id.in_(ids)).all()
        }

        answer_map = {int(a.questionId): a.answer for a in payload.answers}

        auto_total = Decimal("0")
        draft_total = Decimal("0")
        has_subjective = False

        # 清掉可能的旧草稿
        self.db.query(ExamAnswer).filter(ExamAnswer.task_id == task.id).delete(
            synchronize_session=False
        )

        for qid in ids:
            q = questions.get(qid)
            if not q:
                continue
            got = answer_map.get(qid)
            full = float(q.score or 0)

            if q.qtype in OBJECTIVE_TYPES:
                full_correct, ratio = _judge_obj(q.qtype, _norm(q.answer), _norm(got))
                score = Decimal(str(round(full * ratio, 2)))
                auto_total += score
                self.db.add(ExamAnswer(
                    task_id=task.id, question_id=qid, answer=got,
                    is_correct=1 if full_correct else 0,
                    score=score, auto_scored=1,
                ))
            else:
                has_subjective = True
                draft, evidence = _ai_draft_subjective(got, q.answer, full)
                draft_total += Decimal(str(draft))
                # 主观题最终分待复核，score 先留空
                self.db.add(ExamAnswer(
                    task_id=task.id, question_id=qid, answer=got,
                    is_correct=None, score=None, auto_scored=0,
                    ai_draft_score=Decimal(str(draft)), ai_evidence=evidence,
                ))

        task.submitted_at = datetime.now()
        task.duration_sec = payload.durationSec
        task.switch_count = payload.switchCount
        task.status = "reviewing" if has_subjective else "scored"

        self.db.commit()

        result = {
            "taskId": str(task.id),
            "status": task.status,
            "autoScore": float(auto_total),
            "needsReview": has_subjective,
            "switchCount": task.switch_count,
        }

        if not has_subjective:
            # 全客观题：直接生成能力分与评级
            from app.services.review_service import ReviewService
            result["scoring"] = ReviewService(self.db).finalize_scoring(task)
        else:
            result["aiDraftScore"] = float(draft_total)
            result["note"] = "主观题已由 AI 初评，需人工复核后生成最终评级（M5.2）"

        return result
