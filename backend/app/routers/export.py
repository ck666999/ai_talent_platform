"""
导出路由 - 对应接口契约 1.14-1.17
POST /export/prepare, POST /talent/export, GET /exports/{id}, POST /logs/export
"""
from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.services.export_service import ExportService
from app.schemas.export import (
    ExportPrepareRequest,
    ExportPrepareResponse,
    TalentExportRequest,
    TalentExportResponse,
    LogsExportRequest,
    LogsExportResponse,
    ExportStatusResponse,
)
from app.core.deps import get_current_user, require_perm
from typing import Optional

router = APIRouter(prefix="/export", tags=["导出"])


@router.post("/prepare", response_model=ExportPrepareResponse, summary="导出前置校验")
def export_prepare(
    req: ExportPrepareRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """导出前置校验，返回字段清单 + 行数估算 + confirmToken"""
    service = ExportService(db)
    result = service.prepare_export(
        export_type=req.export_type,
        query_params=req.query_params,
        current_user=current_user,
    )
    return ExportPrepareResponse(
        code=0,
        message="success",
        data=result,
        trace_id=None,
    )


@router.post("/talent", response_model=TalentExportResponse, summary="提交档案导出")
def export_talent(
    req: TalentExportRequest,
    db: Session = Depends(get_db),
    current_user=Depends(require_perm("talent:read")),
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
):
    """提交档案导出（异步），须带 confirmToken + Idempotency-Key。
    同一 Idempotency-Key 重复提交不会产生多条导出任务，直接返回首次结果。"""
    from app.core.idempotency import run_idempotent

    service = ExportService(db)

    def _do():
        return service.submit_export(
            export_type="talent",
            confirm_token=req.confirm_token,
            query_params=req.query_params,
            current_user=current_user,
        )

    result = run_idempotent(db, idempotency_key, int(current_user.id), "export.talent", _do)

    return TalentExportResponse(
        code=0,
        message="success",
        data=result,
        trace_id=None,
    )


# ============================================================
# 我的导出记录（导出中心页）。静态段必须声明在 /{export_id} 之前，
# 否则 "mine" 会被当作 export_id 解析成 422。
# ============================================================
@router.get("/mine", response_model=ExportStatusResponse, summary="我的导出记录")
def list_my_exports(
    page: int = 1,
    page_size: int = 20,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    result = ExportService(db).list_my_exports(
        user_id=int(current_user.id), page=page, page_size=page_size
    )
    return ExportStatusResponse(code=0, message="success", data=result, trace_id=None)


@router.get("/{export_id}", response_model=ExportStatusResponse, summary="查询导出进度")
def get_export_status(
    export_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """查询导出进度，完成时返回下载链接"""
    service = ExportService(db)
    result = service.get_export_status(export_id=export_id, user_id=int(current_user.id))
    return ExportStatusResponse(
        code=0,
        message="success",
        data=result,
        trace_id=None,
    )


@router.post("/logs", response_model=TalentExportResponse, summary="提交操作日志导出")
def export_logs(
    req: LogsExportRequest,
    db: Session = Depends(get_db),
    current_user=Depends(require_perm("log:export")),
):
    """提交操作日志导出（异步），导出行为本身也记日志"""
    service = ExportService(db)
    try:
        result = service.submit_export(
            export_type="log",
            confirm_token=req.confirm_token,
            query_params=req.query_params,
            current_user=current_user,
        )
    except Exception as e:
        if hasattr(e, "status_code") and e.status_code in (400, 403):
            raise e
        raise HTTPException(status_code=500, detail="导出失败")

    return TalentExportResponse(
        code=0,
        message="success",
        data=result,
        trace_id=None,
    )
