"""
角色路由 - 对应接口契约 1.7-1.8
GET /roles, PUT /roles/{id}/perms
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.services.role_service import RoleService
from app.schemas.role import (
    RoleListRequest,
    RoleListResponse,
    RolePermsRequest,
    RolePermsResponse,
)
from app.core.deps import get_current_user, require_perm
from typing import Optional

router = APIRouter(prefix="/roles", tags=["角色管理"])


@router.get("/perms/all", summary="全部权限点（按模块分组）")
def list_all_perms(
    db: Session = Depends(get_db),
    current_user=Depends(require_perm("role:read")),
):
    """权限矩阵渲染用。注意：静态段必须声明在 /{role_id} 之前。"""
    return RoleListResponse(
        code=0,
        message="success",
        data=RoleService(db).list_all_perms(),
        trace_id=None,
    )


@router.get("/{role_id}", summary="角色详情（含当前权限码与数据范围）")
def get_role_detail(
    role_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_perm("role:read")),
):
    return RoleListResponse(
        code=0,
        message="success",
        data=RoleService(db).get_role_detail(role_id),
        trace_id=None,
    )


@router.get("", response_model=RoleListResponse, summary="角色列表")
def list_roles(
    page: int = 1,
    page_size: int = 20,
    keyword: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user=Depends(require_perm("role:read")),
):
    """获取角色列表，所有登录用户可读"""
    service = RoleService(db)
    result = service.list_roles(page=page, page_size=page_size, keyword=keyword)
    return RoleListResponse(
        code=0,
        message="success",
        data=result,
        trace_id=None,
    )


@router.put("/{role_id}/perms", response_model=RolePermsResponse, summary="配置角色权限点")
def configure_role_perms(
    role_id: int,
    perm_req: RolePermsRequest,
    db: Session = Depends(get_db),
    current_user=Depends(require_perm("role:write")),
):
    """配置角色权限点，保存后清除该角色所有用户的权限缓存"""
    service = RoleService(db)
    try:
        affected = service.configure_role_perms(
            role_id=role_id,
            perm_codes=perm_req.perm_codes,
            data_scope=perm_req.data_scope,
        )
    except Exception as e:
        if hasattr(e, "status_code") and e.status_code == 404:
            raise e
        raise HTTPException(status_code=500, detail="配置角色权限失败")

    return RolePermsResponse(
        code=0,
        message="success",
        data={"affected_users": affected},
        trace_id=None,
    )