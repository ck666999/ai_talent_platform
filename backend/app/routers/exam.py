"""
M5 测评路由 - 接口清单 45-54

注意 /exam/tasks/{id}/submit 走 token 认证，不依赖登录态
（被测评者可能是候选人，没有系统账号，M5.1）
"""
from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_perm
from app.core.permission_context import load_perm_context
from app.schemas.exam import (
    PaperGenerateRequest,
    QuestionCreateRequest,
    RatingConfirmRequest,
    ReviewSubmitRequest,
    TaskCreateRequest,
    TaskSubmitRequest,
)
from app.schemas.talent import ApiResponse
from app.services.exam_task_service import ExamTaskService
from app.services.question_service import QuestionService
from app.services.review_service import ReviewService

router = APIRouter(prefix="/exam", tags=["M5 智能测评"])


# ============================================================
# 45 / 46 题库
# ============================================================
@router.get("/questions", summary="题库列表")
def list_questions(
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=100, alias="pageSize"),
    category: Optional[str] = None,
    qtype: Optional[str] = None,
    difficulty: Optional[str] = None,
    keyword: Optional[str] = None,
    db: Session = Depends(get_db),
    user=Depends(require_perm("exam:question")),
):
    data = QuestionService(db).list_questions(
        page, pageSize, category, qtype, difficulty, keyword
    )
    return ApiResponse(code=0, data=data)


@router.post("/questions", status_code=status.HTTP_201_CREATED, summary="新增题目")
def create_question(
    payload: QuestionCreateRequest,
    db: Session = Depends(get_db),
    user=Depends(require_perm("exam:question")),
):
    ctx = load_perm_context(db, user)
    q = QuestionService(db).create_question(ctx, payload)
    return ApiResponse(code=0, data={"id": str(q.id)})


@router.get("/questions/{question_id}", summary="题目详情（题库管理，含答案与选项）")
def get_question(
    question_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_perm("exam:question")),
):
    return ApiResponse(code=0, data=QuestionService(db).get_question(question_id))


@router.put("/questions/{question_id}", summary="编辑题目")
def update_question(
    question_id: int,
    payload: QuestionCreateRequest,
    db: Session = Depends(get_db),
    user=Depends(require_perm("exam:question")),
):
    q = QuestionService(db).update_question(question_id, payload)
    return ApiResponse(code=0, data={"id": str(q.id)})


@router.delete("/questions/{question_id}", summary="删除题目（软删除）")
def delete_question(
    question_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_perm("exam:question")),
):
    QuestionService(db).delete_question(question_id)
    return ApiResponse(code=0, data=None)


# ============================================================
# 47 组卷 + 试卷列表
# ============================================================
@router.get("/papers", summary="已生成试卷列表")
def list_papers(
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=100, alias="pageSize"),
    category: Optional[str] = None,
    keyword: Optional[str] = None,
    db: Session = Depends(get_db),
    user=Depends(require_perm("exam:question")),
):
    data = QuestionService(db).list_papers(page, pageSize, category, keyword)
    return ApiResponse(code=0, data=data)


@router.post("/papers/generate", summary="规则组卷（难度 5:3:2）")
def generate_paper(
    payload: PaperGenerateRequest,
    db: Session = Depends(get_db),
    user=Depends(require_perm("exam:question")),
):
    ctx = load_perm_context(db, user)
    data = QuestionService(db).generate_paper(ctx, payload)
    return ApiResponse(code=0, data=data)


# ============================================================
# 48 / 49 发起测评与链接
# ============================================================
@router.get("/tasks", summary="测评任务列表")
def list_tasks(
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=100, alias="pageSize"),
    batchName: Optional[str] = None,
    status: Optional[str] = None,
    db: Session = Depends(get_db),
    user=Depends(require_perm("exam:task")),
):
    ctx = load_perm_context(db, user)
    data = ExamTaskService(db).list_tasks(ctx, page, pageSize, batchName, status)
    return ApiResponse(code=0, data=data)


@router.post("/tasks", status_code=status.HTTP_201_CREATED, summary="发起测评")
def create_tasks(
    payload: TaskCreateRequest,
    db: Session = Depends(get_db),
    user=Depends(require_perm("exam:task")),
):
    ctx = load_perm_context(db, user)
    data = ExamTaskService(db).create_tasks(ctx, payload)
    return ApiResponse(code=0, data=data)


@router.delete("/tasks/{task_id}", summary="作废测评任务（软删除）")
def delete_task(
    task_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_perm("exam:task")),
):
    ExamTaskService(db).delete_task(task_id)
    return ApiResponse(code=0, data=None)


@router.get("/tasks/{task_id}/link", summary="获取答题链接")
def get_task_link(
    task_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_perm("exam:task")),
):
    data = ExamTaskService(db).get_link(task_id)
    return ApiResponse(code=0, data=data)


# ============================================================
# 50 提交答卷（token 认证，无登录态）
# ============================================================
@router.get("/answer/{token}", summary="凭 token 取题目（答题页用，不含答案）")
def get_answer_paper(token: str, db: Session = Depends(get_db)):
    """被测评者打开答题链接时取题，无需登录态"""
    data = ExamTaskService(db).get_paper_by_token(token)
    return ApiResponse(code=0, data=data)


@router.post("/answer/{token}/submit", summary="凭 token 提交答卷（无登录态）")
def submit_by_token(
    token: str,
    payload: TaskSubmitRequest,
    db: Session = Depends(get_db),
):
    """答题页用：路径带 token，body 里的 token 以路径为准"""
    payload.token = token
    data = ExamTaskService(db).submit(payload)
    return ApiResponse(code=0, data=data)


@router.post("/tasks/{task_id}/submit", summary="提交答卷")
def submit_task(
    task_id: int,
    payload: TaskSubmitRequest,
    db: Session = Depends(get_db),
):
    """被测评者用一次性链接作答；不带 JWT，凭 token 校验"""
    data = ExamTaskService(db).submit(payload)
    return ApiResponse(code=0, data=data)


# ============================================================
# 51 / 52 复核
# ============================================================
@router.get("/reviews", summary="待复核列表（超 48h 标红）")
def list_reviews(
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=100, alias="pageSize"),
    onlyOverdue: bool = False,
    db: Session = Depends(get_db),
    user=Depends(require_perm("exam:review")),
):
    ctx = load_perm_context(db, user)
    data = ReviewService(db).pending_list(ctx, page, pageSize, onlyOverdue)
    return ApiResponse(code=0, data=data)


@router.get("/reviews/{task_id}/detail", summary="复核详情（含主观题与 AI 初评）")
def review_detail(
    task_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_perm("exam:review")),
):
    ctx = load_perm_context(db, user)
    data = ReviewService(db).review_detail(ctx, task_id)
    return ApiResponse(code=0, data=data)


@router.post("/reviews/{task_id}/score", summary="提交复核分数")
def submit_review(
    task_id: int,
    payload: ReviewSubmitRequest,
    db: Session = Depends(get_db),
    user=Depends(require_perm("exam:review")),
):
    ctx = load_perm_context(db, user)
    data = ReviewService(db).submit_review(ctx, task_id, payload)
    return ApiResponse(code=0, data=data)


# ============================================================
# 53 / 54 评级
# ============================================================
@router.post("/ratings/{rating_id}/confirm", summary="确认评级")
def confirm_rating(
    rating_id: int,
    payload: RatingConfirmRequest,
    db: Session = Depends(get_db),
    user=Depends(require_perm("exam:rating")),
):
    ctx = load_perm_context(db, user)
    data = ReviewService(db).confirm_rating(ctx, rating_id, payload)
    return ApiResponse(code=0, data=data)


@router.get("/ratings", summary="评级列表")
def list_ratings(
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=100, alias="pageSize"),
    grade: Optional[str] = None,
    batchName: Optional[str] = None,
    db: Session = Depends(get_db),
    user=Depends(require_perm("exam:rating")),
):
    ctx = load_perm_context(db, user)
    data = ReviewService(db).list_ratings(ctx, page, pageSize, grade, batchName)
    return ApiResponse(code=0, data=data)
