"""
权限申请单路由 - M1 审批流
POST /auth-applications            提交申请（auth:apply，全员）
GET  /auth-applications            列表（scope=mine 本人；scope=all 需 auth:approve）
POST /auth-applications/{id}/approve 审批通过（auth:approve）
POST /auth-applications/{id}/reject  驳回（auth:approve，必填意见）
POST /auth-applications/{id}/cancel  撤销（申请人本人）
"""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_perm
from app.db.session import get_db
from app.models.sys_user import SysUser
from app.schemas.auth_application import (
    AuthApplyRequest,
    AuthDecisionRequest,
    AuthApplicationListResponse,
    AuthApplicationResponse,
)
from app.services.auth_application_service import AuthApplicationService

router = APIRouter(prefix="/auth-applications", tags=["权限审批"])


@router.post("", summary="提交权限申请")
def apply(
    body: AuthApplyRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(require_perm("auth:apply")),
):
    data = AuthApplicationService(db).apply(current_user, int(body.role_id), body.reason)
    return AuthApplicationResponse(code=0, message="success", data=data)


@router.get("/roles/selectable", summary="可申请的角色（申请表单选项）")
def selectable_roles(
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(require_perm("auth:apply")),
):
    """内置角色去掉 sys_admin（管理员不开放申请，防止权限自我提升）；
    已拥有的角色前端置灰，后端在审批生效时幂等跳过。"""
    from app.models.sys_role import SysRole

    roles = (
        db.query(SysRole)
        .filter(SysRole.is_builtin.is_(True), SysRole.code != "sys_admin")
        .order_by(SysRole.id.asc())
        .all()
    )
    return AuthApplicationListResponse(
        code=0,
        message="success",
        data={"list": [{"id": str(r.id), "code": r.code, "name": r.name} for r in roles]},
    )


@router.get("", summary="申请单列表（mine=我的申请 / all=全部，需审批权）")
def list_applications(
    scope: str = Query("mine", pattern="^(mine|all)$"),
    status: Optional[str] = Query(None, pattern="^(pending|approved|rejected|cancelled)$"),
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
):
    if scope == "all":
        # 审批视图需要独立权限点；本人视图登录即可
        current_user = require_perm("auth:approve")(current_user, db)
    data = AuthApplicationService(db).list(scope, current_user.id, status, page, pageSize)
    return AuthApplicationListResponse(code=0, message="success", data=data)


@router.post("/{app_id}/approve", summary="审批通过（授予角色）")
def approve(
    app_id: int,
    body: AuthDecisionRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(require_perm("auth:approve")),
):
    data = AuthApplicationService(db).decide(app_id, current_user, "approve", body.opinion)
    return AuthApplicationResponse(code=0, message="success", data=data)


@router.post("/{app_id}/reject", summary="驳回（必填意见）")
def reject(
    app_id: int,
    body: AuthDecisionRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(require_perm("auth:approve")),
):
    data = AuthApplicationService(db).decide(app_id, current_user, "reject", body.opinion)
    return AuthApplicationResponse(code=0, message="success", data=data)


@router.post("/{app_id}/cancel", summary="撤销本人待审批申请")
def cancel(
    app_id: int,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
):
    data = AuthApplicationService(db).cancel(app_id, current_user)
    return AuthApplicationResponse(code=0, message="success", data=data)
