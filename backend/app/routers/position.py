"""
M6 岗位路由 - 对应接口契约 3.1-3.4
"""
from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_perm
from app.core.permission_context import load_perm_context
from app.schemas.position import PositionCreateRequest, PositionUpdateRequest
from app.schemas.talent import ApiResponse
from app.services.position_service import PositionService

router = APIRouter(prefix="/positions", tags=["M6 岗位"])


@router.get("", summary="岗位列表")
def list_positions(
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=100, alias="pageSize"),
    status_: Optional[str] = Query(None, alias="status"),
    deptId: Optional[str] = None,
    category: Optional[str] = None,
    keyword: Optional[str] = None,
    db: Session = Depends(get_db),
    user=Depends(require_perm("position:read")),
):
    ctx = load_perm_context(db, user)
    data = PositionService(db).list_positions(
        ctx, page, pageSize, status_, deptId, category, keyword
    )
    return ApiResponse(code=0, data=data)


@router.post("", status_code=status.HTTP_201_CREATED, summary="新建岗位（草稿）")
def create_position(
    payload: PositionCreateRequest,
    db: Session = Depends(get_db),
    user=Depends(require_perm("position:write")),
):
    """业务负责人提交后为草稿，需 HR 发布（M6.1）"""
    ctx = load_perm_context(db, user)
    pos = PositionService(db).create_position(ctx, payload)
    return ApiResponse(code=0, data={"id": str(pos.id), "status": pos.status})


@router.put("/{position_id}", summary="编辑岗位（乐观锁）")
def update_position(
    position_id: int,
    payload: PositionUpdateRequest,
    db: Session = Depends(get_db),
    user=Depends(require_perm("position:write")),
):
    ctx = load_perm_context(db, user)
    version = PositionService(db).update_position(ctx, position_id, payload)
    return ApiResponse(code=0, data={"version": version})


@router.post("/{position_id}/publish", summary="发布岗位")
def publish_position(
    position_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_perm("position:publish")),
):
    ctx = load_perm_context(db, user)
    data = PositionService(db).publish(ctx, position_id)
    return ApiResponse(code=0, data=data)
