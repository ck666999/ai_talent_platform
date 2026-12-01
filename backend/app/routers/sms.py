"""
短信消息管理路由 - 系统侧查看 H5 验证码短信记录

开发环境可看到 dev_code 用于联调；生产环境只返回脱敏内容，验证码列恒为空。
"""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import require_perm
from app.db.session import get_db
from app.schemas.h5 import ApiResponse
from app.services.sms_service import SmsService

router = APIRouter(prefix="/system", tags=["短信消息"])


@router.get("/sms-messages", summary="系统短信消息列表")
def list_sms_messages(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    phone: Optional[str] = None,
    status: Optional[str] = None,
    scene: Optional[str] = None,
    invite_id: Optional[int] = None,
    db: Session = Depends(get_db),
    _=Depends(require_perm("sms:read")),
):
    data = SmsService(db).list_messages(
        page=page,
        page_size=page_size,
        phone=phone,
        status=status,
        scene=scene,
        invite_id=invite_id,
    )
    return ApiResponse(code=0, data=data)
