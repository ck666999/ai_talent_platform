"""
操作日志路由 - 对应接口契约 1.12
GET /logs
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.services.log_service import LogService
from app.schemas.log import LogListRequest, LogListResponse
from app.core.deps import get_current_user, require_perm
from typing import Optional

router = APIRouter(prefix="/logs", tags=["操作日志"])


@router.get("", response_model=LogListResponse, summary="操作日志查询")
def list_logs(
    page: int = 1,
    page_size: int = 20,
    start_at: Optional[str] = None,
    end_at: Optional[str] = None,
    user_id: Optional[str] = None,
    action: Optional[str] = None,
    module: Optional[str] = None,
    result: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user=Depends(require_perm("log:read")),
):
    """操作日志查询，管理员/HR 负责人可读"""
    service = LogService(db)
    result = service.list_logs(
        page=page,
        page_size=page_size,
        start_at=start_at,
        end_at=end_at,
        user_id=user_id,
        action=action,
        module=module,
        result=result,
    )
    return LogListResponse(
        code=0,
        message="success",
        data=result,
        trace_id=None,
    )