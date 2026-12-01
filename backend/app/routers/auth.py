"""
认证路由 - 对应接口契约 1.1-1.3
POST /auth/login, POST /auth/refresh, POST /auth/logout
"""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from typing import Annotated
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.core.deps import security
from app.core.audit import write_audit
from app.services.auth_service import AuthService
from app.schemas.auth import (
    LoginRequest,
    LoginResponse,
    RefreshRequest,
    RefreshResponse,
    LogoutRequest,
    LogoutResponse,
)
from app.core.deps import get_current_user

router = APIRouter(prefix="/auth", tags=["认证"])


@router.post("/login", response_model=LoginResponse, summary="账号密码登录")
def login(
    login_req: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """密码错误不区分"账号不存在"，统一返回 40102；连续 5 次失败锁定 15 分钟（423/40105）。
    AppException（含锁定 423）交给全局异常处理器，此处不吞异常。"""
    service = AuthService(db)
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    try:
        result = service.login(login_req.username, login_req.password)
    except Exception as exc:
        # 登录失败必须留痕：连续失败/锁定是安全事件，事后要能查是哪个 IP 在试。
        # 此处不记录密码，只记用户名与来源。
        write_audit(
            action="login",
            module="m1",
            result="denied",
            after_val={"username": login_req.username},
            ip=ip,
            ua=ua,
        )
        raise exc

    _uid = (result.get("user") or {}).get("id")
    write_audit(
        action="login",
        module="m1",
        result="success",
        user_id=int(_uid) if _uid and str(_uid).isdigit() else None,
        after_val={"username": login_req.username},
        ip=ip,
        ua=ua,
    )

    return LoginResponse(
        code=0,
        message="success",
        data=result,
        trace_id=None,  # 实际应从请求上下文获取
    )


@router.post("/refresh", response_model=RefreshResponse, summary="刷新访问令牌")
def refresh(
    refresh_req: RefreshRequest,
    db: Session = Depends(get_db),
):
    """refreshToken 过期需重新登录"""
    service = AuthService(db)
    try:
        result = service.refresh(refresh_req.refresh_token)
    except Exception as e:
        if hasattr(e, "status_code") and e.status_code == 401:
            raise e
        raise HTTPException(status_code=500, detail="刷新失败")

    return RefreshResponse(
        code=0,
        message="success",
        data=result,
        trace_id=None,
    )


@router.post("/logout", response_model=LogoutResponse, summary="登出")
def logout(
    logout_req: LogoutRequest,
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(security)],
    db: Session = Depends(get_db),
):
    """使当前 accessToken 失效（jti 写入黑名单表）"""
    service = AuthService(db)
    service.logout(credentials.credentials)
    return LogoutResponse(code=0, message="success", data=None, trace_id=None)