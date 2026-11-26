"""
用户路由 - 对应接口契约 1.4-1.6 及 1.6.1
GET /users, POST /users, PUT /users/{id}, DELETE /users/{id}
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.services.user_service import UserService
from app.schemas.user import (
    UserListRequest,
    UserListResponse,
    UserCreateRequest,
    UserCreateResponse,
    UserUpdateRequest,
    UserUpdateResponse,
    UserDeleteResponse,
)
from app.core.deps import get_current_user, require_perm
from typing import Optional

router = APIRouter(prefix="/users", tags=["用户管理"])


@router.get("", response_model=UserListResponse, summary="用户列表")
def list_users(
    page: int = 1,
    page_size: int = 20,
    keyword: Optional[str] = None,
    dept_id: Optional[str] = None,
    role_code: Optional[str] = None,
    status: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user=Depends(require_perm("user:read")),
):
    """获取用户列表，支持分页和过滤"""
    service = UserService(db)
    result = service.list_users(
        page=page,
        page_size=page_size,
        keyword=keyword,
        dept_id=dept_id,
        role_code=role_code,
        status=status,
        current_user_id=int(current_user.id),
    )
    return UserListResponse(
        code=0,
        message="success",
        data=result,
        trace_id=None,
    )


@router.post("", response_model=UserCreateResponse, status_code=status.HTTP_201_CREATED, summary="新建用户")
def create_user(
    user_in: UserCreateRequest,
    db: Session = Depends(get_db),
    current_user=Depends(require_perm("user:write")),
):
    """新建用户，初始密码可自动生成"""
    service = UserService(db)
    try:
        user = service.create_user(user_in)
    except Exception as e:
        if hasattr(e, "status_code") and e.status_code == 409:
            raise e
        raise HTTPException(status_code=500, detail="创建用户失败")

    return UserCreateResponse(
        code=0,
        message="success",
        data={
            "id": str(user.id),
            "init_password": user_in.init_password or "default1234",
        },
        trace_id=None,
    )


@router.put("/{user_id}", response_model=UserUpdateResponse, summary="编辑用户")
def update_user(
    user_id: int,
    user_in: UserUpdateRequest,
    db: Session = Depends(get_db),
    current_user=Depends(require_perm("user:write")),
):
    """编辑用户信息，支持并发修改检测"""
    service = UserService(db)
    try:
        user = service.update_user(user_id, user_in)
    except Exception as e:
        if hasattr(e, "status_code") and e.status_code == 404:
            raise e
        raise HTTPException(status_code=500, detail="更新用户失败")

    return UserUpdateResponse(code=0, message="success", data=None, trace_id=None)


@router.delete("/{user_id}", response_model=UserDeleteResponse, summary="删除用户")
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_perm("user:write")),
):
    """删除用户（契约 1.6.1）：软删除 + 立即禁用 + 剥离角色，写操作由全局中间件审计"""
    service = UserService(db)
    try:
        result = service.delete_user(user_id, operator_id=int(current_user.id))
    except Exception as e:
        if hasattr(e, "status_code") and e.status_code in (404, 409):
            raise e
        raise HTTPException(status_code=500, detail="删除用户失败")

    return UserDeleteResponse(code=0, message="success", data=result, trace_id=None)