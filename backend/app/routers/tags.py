"""
M2 标签路由 - 对应接口契约 2.13 / 2.15 / 2.16
"""
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_perm
from app.core.permission_context import load_perm_context
from app.schemas.talent import ApiResponse
from app.schemas.tag import TagCreateRequest, TagAdjustRequest
from app.services.tag_service import TagService
from app.services.talent_service import TalentService
from typing import Optional

router = APIRouter(tags=["M2 标签体系"])


@router.get("/tags", summary="标签树（5 大类）")
def get_tags(
    categoryCode: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    user=Depends(require_perm("talent:read")),
):
    data = TagService(db).get_tag_tree(categoryCode)
    return ApiResponse(code=0, data=data)


@router.post("/tags", status_code=status.HTTP_201_CREATED, summary="新增标签")
def create_tag(
    payload: TagCreateRequest,
    db: Session = Depends(get_db),
    user=Depends(require_perm("talent:tag")),
):
    """新增标签只对新解析档案生效，存量不自动重算（M2 D3.1）"""
    tag_id = TagService(db).create_tag(
        payload.categoryCode, payload.code, payload.name, payload.ruleExpr
    )
    return ApiResponse(code=0, data={"id": str(tag_id)})


@router.post("/talent/{profile_id}/tags", summary="人工调整档案标签")
def adjust_tags(
    profile_id: int,
    payload: TagAdjustRequest,
    db: Session = Depends(get_db),
    user=Depends(require_perm("talent:tag")),
):
    """
    人工调整后 locked=1，后续自动重算不覆盖（M2 D3.2 优先级最高）。
    """
    ctx = load_perm_context(db, user)
    TalentService(db).get_profile(ctx, profile_id)   # 行级校验，无权限 404
    tags = TagService(db).adjust_tags(ctx, profile_id, payload)
    return ApiResponse(code=0, data={"tags": tags})
