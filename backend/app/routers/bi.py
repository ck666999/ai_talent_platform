"""
M4 数据决策问数路由 - 接口契约 3.4（8 个接口）

权限：
    - GET /bi/metrics：bi:read（查看指标清单）
    - PUT /bi/metrics/{code}/scope：仅系统管理员
    - POST /bi/ask：bi:ask（自然语言问数）
    - POST /bi/ask/{sessionId}/followup：bi:ask（追问）
    - GET /bi/tasks/{taskId}：bi:ask（异步结果）
    - POST /bi/reports/generate：bi:report（生成月报，管理层/HR 负责人）
    - GET /bi/reports：bi:report（报告历史）
    - GET /bi/reports/{id}/export：bi:report + bi:export（导出报告）
"""
from typing import Optional

from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db, require_perm
from app.core.permission_context import load_perm_context
from app.models.bi_report import BiReport
from app.schemas.talent import ApiResponse
from app.services.bi_service import BiService

router = APIRouter(tags=["M4 数据决策问数"])


# ============================================================
# 37 预置指标清单
# ============================================================
@router.get("/bi/metrics", summary="预置指标清单")
def list_metrics(
    db: Session = Depends(get_db),
    user=Depends(require_perm("bi:ask")),
):
    ctx = load_perm_context(db, user)
    data = BiService(db).list_metrics(ctx)
    return ApiResponse(code=0, data=data)


# ============================================================
# 38 调整指标可见范围（仅系统管理员）
# ============================================================
@router.put("/bi/metrics/{metric_code}/scope", summary="调整指标可见范围")
def set_metric_scope(
    metric_code: str,
    scope: str = Query(..., description="mgmt|hr_lead|biz_lead|all"),
    db: Session = Depends(get_db),
    user=Depends(require_perm("bi:metric:config")),
):
    ctx = load_perm_context(db, user)
    data = BiService(db).set_metric_scope(ctx, metric_code, scope)
    return ApiResponse(code=0, data=data)


# ============================================================
# 39 自然语言问数
# ============================================================
@router.post("/bi/ask", summary="自然语言问数（降级模式：规则匹配预置指标）")
def bi_ask(
    question: str = Query(..., min_length=1, max_length=512),
    sessionId: Optional[str] = Query(None, alias="sessionId"),
    asyncMode: Optional[bool] = Query(None, alias="asyncMode"),
    db: Session = Depends(get_db),
    user=Depends(require_perm("bi:ask")),
):
    ctx = load_perm_context(db, user)
    data = BiService(db).ask(ctx, question, session_id=sessionId, async_mode=asyncMode)
    return ApiResponse(code=0, data=data)


# ============================================================
# 40 追问（≤3 轮）
# ============================================================
@router.post("/bi/ask/{session_id}/followup", summary="追问（≤3 轮）")
def bi_followup(
    session_id: str,
    question: str = Query(..., min_length=1, max_length=512),
    db: Session = Depends(get_db),
    user=Depends(require_perm("bi:ask")),
):
    ctx = load_perm_context(db, user)
    data = BiService(db).followup(ctx, session_id, question)
    return ApiResponse(code=0, data=data)


# ============================================================
# 41 异步查询结果
# ============================================================
@router.get("/bi/tasks/{task_id}", summary="异步查询结果")
def get_task_result(
    task_id: str,
    db: Session = Depends(get_db),
    user=Depends(require_perm("bi:ask")),
):
    ctx = load_perm_context(db, user)
    data = BiService(db).get_task_result(ctx, task_id)
    return ApiResponse(code=0, data=data)


# ============================================================
# 42 生成月报
# ============================================================
@router.post("/bi/reports/generate", status_code=status.HTTP_201_CREATED, summary="生成月报")
def generate_report(
    templateId: Optional[int] = Query(None, alias="templateId"),
    period: Optional[str] = Query(None, description="报告期间，如 2026-11"),
    db: Session = Depends(get_db),
    user=Depends(require_perm("bi:report")),
):
    ctx = load_perm_context(db, user)
    data = BiService(db).generate_report(ctx, template_id=templateId, period=period)
    return ApiResponse(code=0, data=data)


# ============================================================
# 43 报告历史
# ============================================================
@router.get("/bi/reports", summary="报告历史")
def list_reports(
    db: Session = Depends(get_db),
    user=Depends(require_perm("bi:report")),
):
    ctx = load_perm_context(db, user)
    data = BiService(db).list_reports(ctx)
    return ApiResponse(code=0, data=data)


# ============================================================
# 44 导出报告（format=json 默认结构化 JSON / format=xlsx Excel 文件）
# ============================================================
@router.get("/bi/reports/{report_id}/export", summary="导出报告")
def export_report(
    report_id: int,
    format: str = "json",
    db: Session = Depends(get_db),
    user=Depends(require_perm("bi:report")),
):
    ctx = load_perm_context(db, user)
    if format == "xlsx":
        payload = BiService(db).export_report_xlsx(ctx, report_id)
        period = (
            db.query(BiReport.period).filter(BiReport.id == report_id).scalar() or report_id
        )
        filename = quote(f"月报_{period}.xlsx")
        return Response(
            content=payload,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
        )
    data = BiService(db).export_report(ctx, report_id)
    return ApiResponse(code=0, data=data)
