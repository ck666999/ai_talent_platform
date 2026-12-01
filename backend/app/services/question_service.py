"""
题库与组卷 - 接口清单 45/46/47，M5.3

组卷规则（规则自适应，非 IRT）：
    难度 5:3:2（易:中:难，M5.4 修订）
    同岗位近 3 个月已用题目降权：last_used_at 为 NULL 的最优先，越早用过越优先
    题库不足时按实际可用数量组卷，并在响应里说明缺口（不静默减题）
"""
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy import or_, func
from sqlalchemy.orm import Session

from app.core.permission_context import PermContext
from app.exceptions import AppException
from app.models.exam_paper import ExamPaper
from app.models.exam_question import ExamQuestion
from app.models.exam_question_option import ExamQuestionOption

DEFAULT_RATIO = {"easy": 0.5, "medium": 0.3, "hard": 0.2}
OBJECTIVE_TYPES = {"single", "multiple", "judge"}
VALID_DIMS = {"knowledge", "analysis", "communication", "experience", "potential", "management"}


class QuestionService:
    def __init__(self, db: Session):
        self.db = db

    # ---------- 47-附 试卷列表 ----------
    def list_papers(
        self,
        page: int,
        page_size: int,
        category: Optional[str] = None,
        keyword: Optional[str] = None,
    ) -> dict:
        """已生成的试卷列表。

        组卷后试卷落 exam_paper 表，但没有查询口的话，用户刷新页面就再也找不到
        刚生成的试卷（前端只有内存态），这是 M5 可用性的硬缺口。
        """
        q = self.db.query(ExamPaper)
        if category:
            q = q.filter(ExamPaper.category == category)
        if keyword:
            q = q.filter(ExamPaper.name.like(f"%{keyword}%"))

        total = q.count()
        rows = (
            q.order_by(ExamPaper.id.desc())
            .offset((page - 1) * page_size).limit(page_size).all()
        )
        return {
            "list": [
                {
                    "paperId": str(r.id),
                    "name": r.name,
                    "category": r.category,
                    "totalScore": float(r.total_score) if r.total_score is not None else None,
                    "questionCount": len(r.question_ids or []),
                    "generator": r.generator,
                    "createdAt": r.created_at.isoformat() + "+08:00" if r.created_at else None,
                }
                for r in rows
            ],
            "total": total,
            "page": page,
            "pageSize": page_size,
        }

    # ---------- 45 列表 ----------
    def list_questions(
        self,
        page: int,
        page_size: int,
        category: Optional[str] = None,
        qtype: Optional[str] = None,
        difficulty: Optional[str] = None,
        keyword: Optional[str] = None,
    ) -> dict:
        q = self.db.query(ExamQuestion).filter(ExamQuestion.deleted_at.is_(None))
        if category:
            q = q.filter(ExamQuestion.category == category)
        if qtype:
            q = q.filter(ExamQuestion.qtype == qtype)
        if difficulty:
            q = q.filter(ExamQuestion.difficulty == difficulty)
        if keyword:
            q = q.filter(ExamQuestion.stem.like(f"%{keyword}%"))

        total = q.count()
        rows = (
            q.order_by(ExamQuestion.id.desc())
            .offset((page - 1) * page_size).limit(page_size).all()
        )
        return {
            "list": [
                {
                    "id": str(r.id),
                    "category": r.category,
                    "qtype": r.qtype,
                    "difficulty": r.difficulty,
                    "stem": r.stem,
                    "knowledgePoint": r.knowledge_point,
                    "dimCode": r.dim_code,
                    "score": float(r.score) if r.score is not None else None,
                    "enabled": bool(r.enabled),
                    "lastUsedAt": r.last_used_at.isoformat() + "+08:00" if r.last_used_at else None,
                }
                for r in rows
            ],
            "total": total,
            "page": page,
            "pageSize": page_size,
        }

    # ---------- 46 新增 ----------
    def _validate_payload(self, payload) -> None:
        """题目字段校验，新增/编辑共用。"""
        if payload.category not in ("tech", "sales", "function", "management"):
            raise AppException(status_code=400, detail="岗位类别非法", code="40000")
        if payload.qtype not in ("single", "multiple", "judge", "subjective"):
            raise AppException(status_code=400, detail="题型非法", code="40000")
        if payload.difficulty not in ("easy", "medium", "hard"):
            raise AppException(status_code=400, detail="难度非法", code="40000")
        if payload.dimCode and payload.dimCode not in VALID_DIMS:
            raise AppException(status_code=400, detail="能力维度非法", code="40000")
        if payload.qtype in OBJECTIVE_TYPES:
            if not payload.answer:
                raise AppException(status_code=400, detail="客观题必须提供标准答案", code="40000")
            if payload.qtype in ("single", "multiple") and len(payload.options) < 2:
                raise AppException(status_code=400, detail="选择题至少 2 个选项", code="40000")

    def create_question(self, ctx: PermContext, payload) -> ExamQuestion:
        self._validate_payload(payload)

        q = ExamQuestion(
            tenant_id=1,
            category=payload.category,
            qtype=payload.qtype,
            difficulty=payload.difficulty,
            stem=payload.stem,
            answer=payload.answer,
            knowledge_point=payload.knowledgePoint,
            dim_code=payload.dimCode,
            score=Decimal(str(payload.score)),
            enabled=1,
            created_by=ctx.user_id,
        )
        self.db.add(q)
        self.db.flush()

        for idx, opt in enumerate(payload.options):
            self.db.add(ExamQuestionOption(
                question_id=q.id, opt_key=opt.key, content=opt.content, sort_no=idx
            ))
        self.db.commit()
        self.db.refresh(q)
        return q

    # ---------- 题目详情 / 编辑 / 删除（题库管理页用） ----------
    def get_question(self, question_id: int) -> dict:
        """题目详情（管理员维护用，含答案与选项）。"""
        q = self.db.query(ExamQuestion).filter(
            ExamQuestion.id == question_id, ExamQuestion.deleted_at.is_(None)
        ).first()
        if not q:
            raise AppException(status_code=404, detail="题目不存在", code="40401")
        opts = (
            self.db.query(ExamQuestionOption)
            .filter(ExamQuestionOption.question_id == question_id)
            .order_by(ExamQuestionOption.sort_no)
            .all()
        )
        return {
            "id": str(q.id),
            "category": q.category,
            "qtype": q.qtype,
            "difficulty": q.difficulty,
            "stem": q.stem,
            "answer": q.answer,
            "knowledgePoint": q.knowledge_point,
            "dimCode": q.dim_code,
            "score": float(q.score) if q.score is not None else None,
            "enabled": bool(q.enabled),
            "options": [{"key": o.opt_key, "content": o.content} for o in opts],
        }

    def update_question(self, question_id: int, payload) -> ExamQuestion:
        self._validate_payload(payload)
        q = self.db.query(ExamQuestion).filter(
            ExamQuestion.id == question_id, ExamQuestion.deleted_at.is_(None)
        ).first()
        if not q:
            raise AppException(status_code=404, detail="题目不存在", code="40401")
        q.category = payload.category
        q.qtype = payload.qtype
        q.difficulty = payload.difficulty
        q.stem = payload.stem
        q.answer = payload.answer
        q.knowledge_point = payload.knowledgePoint
        q.dim_code = payload.dimCode
        q.score = Decimal(str(payload.score))
        # 选项整体替换（题目选项数量少，删除重建比逐条 diff 简单可靠）
        self.db.query(ExamQuestionOption).filter(
            ExamQuestionOption.question_id == question_id
        ).delete(synchronize_session=False)
        for idx, opt in enumerate(payload.options):
            self.db.add(ExamQuestionOption(
                question_id=question_id, opt_key=opt.key, content=opt.content, sort_no=idx
            ))
        self.db.commit()
        self.db.refresh(q)
        return q

    def delete_question(self, question_id: int) -> None:
        """软删除题目，避免已生成试卷引用失效。"""
        q = self.db.query(ExamQuestion).filter(
            ExamQuestion.id == question_id, ExamQuestion.deleted_at.is_(None)
        ).first()
        if not q:
            raise AppException(status_code=404, detail="题目不存在", code="40401")
        q.enabled = 0
        q.deleted_at = datetime.now()
        self.db.commit()

    # ---------- 47 组卷 ----------
    def generate_paper(self, ctx: PermContext, payload) -> dict:
        category = payload.category
        count = payload.questionCount

        # 三档显式分配（schema 已校验总和≈1）；先按比例取整，中档吃余数保证总数不漂移
        easy_n = int(round(count * payload.easyRatio))
        hard_n = int(round(count * payload.hardRatio))
        medium_n = count - easy_n - hard_n
        if medium_n < 0:
            # 极端比例（如 easy=hard=0.6）下余数为负：从最大档扣减
            if payload.easyRatio >= payload.hardRatio:
                easy_n = max(0, count - hard_n)
            else:
                hard_n = max(0, count - easy_n)
            medium_n = 0

        picked: list[ExamQuestion] = []
        shortage = {}

        # 按难度抽取；同一难度内 last_used_at 为空优先、越早用过越优先（近 3 个月降权）
        for diff, need in (("easy", easy_n), ("medium", medium_n), ("hard", hard_n)):
            if need <= 0:
                continue
            dq = self.db.query(ExamQuestion).filter(
                ExamQuestion.category == category,
                ExamQuestion.difficulty == diff,
                ExamQuestion.deleted_at.is_(None),
                ExamQuestion.enabled == 1,
            )
            # 不要主观题时，基础抽题就要排除（否则后面补维度会再拉进来）
            if not payload.includeSubjective:
                dq = dq.filter(ExamQuestion.qtype != "subjective")
            rows = (
                dq.order_by(
                    func.coalesce(ExamQuestion.last_used_at, datetime(1970, 1, 1)).asc()
                )
                .limit(need)
                .all()
            )
            picked.extend(rows)
            if len(rows) < need:
                shortage[diff] = need - len(rows)

        if not picked:
            raise AppException(
                status_code=400,
                detail=f"题库中无可用题目（category={category}），请先导入题目",
                code="40000",
            )

        # 维度覆盖：能力画像是六维的，只抽到 2 维会让 M6 匹配时其余维度权重落空
        # 优先级：维度覆盖 > 难度精确比例（难度偏差会在 note 里说明）
        covered = {q.dim_code for q in picked if q.dim_code}
        all_dims = {
            d for (d,) in self.db.query(ExamQuestion.dim_code)
            .filter(
                ExamQuestion.category == category,
                ExamQuestion.deleted_at.is_(None),
                ExamQuestion.enabled == 1,
                ExamQuestion.dim_code.isnot(None),
            ).distinct().all()
        }
        missing_dims = all_dims - covered
        replaced = []

        for dim in missing_dims:
            cq = self.db.query(ExamQuestion).filter(
                ExamQuestion.category == category,
                ExamQuestion.dim_code == dim,
                ExamQuestion.deleted_at.is_(None),
                ExamQuestion.enabled == 1,
            )
            if not payload.includeSubjective:
                cq = cq.filter(ExamQuestion.qtype != "subjective")
            cand = cq.order_by(
                func.coalesce(ExamQuestion.last_used_at, datetime(1970, 1, 1)).asc()
            ).first()
            if not cand or cand in picked:
                continue

            if len(picked) < count:
                picked.append(cand)
                replaced.append({"added": dim})
            else:
                # 题量已满：替换掉当前维度里题数最多、且非主观题的那一道
                cnt = Counter(q.dim_code for q in picked if q.dim_code)
                victim = None
                for q in reversed(picked):
                    if q.qtype in OBJECTIVE_TYPES and cnt.get(q.dim_code, 0) > 1:
                        victim = q
                        break
                if victim:
                    picked[picked.index(victim)] = cand
                    replaced.append({"added": dim, "replaced": victim.dim_code})


        # 主观题：需要复核，至少要有一道才能验证复核链路
        if payload.includeSubjective:
            has_subj = any(q.qtype == "subjective" for q in picked)
            if not has_subj:
                subj = (
                    self.db.query(ExamQuestion)
                    .filter(
                        ExamQuestion.category == category,
                        ExamQuestion.qtype == "subjective",
                        ExamQuestion.deleted_at.is_(None),
                        ExamQuestion.enabled == 1,
                    )
                    .order_by(func.coalesce(ExamQuestion.last_used_at, datetime(1970, 1, 1)).asc())
                    .first()
                )
                if subj and subj not in picked:
                    # 替换一道同难度的客观题，保持题量
                    for i, q in enumerate(picked):
                        if q.qtype in OBJECTIVE_TYPES and q.difficulty == subj.difficulty:
                            picked[i] = subj
                            break
                    else:
                        picked[-1] = subj

        total_score = sum(float(q.score or 0) for q in picked)
        ids = [q.id for q in picked]

        paper = ExamPaper(
            name=payload.name or f"{category} 测评卷 {datetime.now():%Y%m%d%H%M}",
            category=category,
            question_ids=ids,
            total_score=Decimal(str(round(total_score, 2))),
            generator="rule",
        )
        self.db.add(paper)
        self.db.flush()

        # 标记使用时间（供下次降权）
        now = datetime.now()
        self.db.query(ExamQuestion).filter(ExamQuestion.id.in_(ids)).update(
            {"last_used_at": now}, synchronize_session=False
        )
        self.db.commit()
        self.db.refresh(paper)

        composition = {
            "easy": sum(1 for q in picked if q.difficulty == "easy"),
            "medium": sum(1 for q in picked if q.difficulty == "medium"),
            "hard": sum(1 for q in picked if q.difficulty == "hard"),
            "subjective": sum(1 for q in picked if q.qtype == "subjective"),
        }
        dim_coverage = sorted({q.dim_code for q in picked if q.dim_code})

        notes = []
        if shortage:
            notes.append("题库不足，已按实际可用题量组卷")
        if replaced:
            notes.append("为保证能力维度覆盖，调整了部分题目（难度比例略有偏差）")
        if len(dim_coverage) < len(all_dims):
            notes.append(f"仅覆盖 {len(dim_coverage)}/{len(all_dims)} 个维度，画像将缺失其余维度")

        return {
            "paperId": str(paper.id),
            "name": paper.name,
            "totalScore": float(paper.total_score),
            "questionCount": len(ids),
            "composition": composition,
            "dimCoverage": dim_coverage,
            "shortage": shortage,
            "dimAdjust": replaced,
            "note": "；".join(notes) if notes else None,
        }
