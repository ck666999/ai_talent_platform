"""
依赖注入 - 数据库 Session、当前用户、权限校验
严格遵循接口契约 §〇·二 JWT 声明与权限下发
"""
from typing import Annotated
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError
from app.core.security import decode_token
from app.db.session import SessionLocal
from app.models.sys_user import SysUser

# Bearer Token 方案
security = HTTPBearer()


def get_db():
    """数据库 Session 依赖"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(security)],
    db: Annotated[SessionLocal, Depends(get_db)],
) -> SysUser:
    """从 JWT 令牌获取当前用户"""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="凭据无效",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_token(credentials.credentials)
        if payload is None:
            raise credentials_exception
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    # 黑名单校验：登出/刷新轮换拉黑的 jti 立即失效
    jti = payload.get("jti")
    if jti:
        from app.models.sys_token_blacklist import SysTokenBlacklist
        if db.get(SysTokenBlacklist, jti):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="登录状态已失效，请重新登录",
                headers={"WWW-Authenticate": "Bearer"},
            )

    # 候选人 token 不得访问员工端接口（scope 隔离）
    if payload.get("scope") == "candidate":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="凭据无效",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.query(SysUser).filter(SysUser.username == username).first()
    if user is None:
        raise credentials_exception
    if user.status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="账号已被禁用"
        )
    return user


def require_perm(perm_code: str):
    """权限依赖工厂：检查当前用户是否拥有指定权限点"""
    def permission_checker(
        current_user: Annotated[SysUser, Depends(get_current_user)],
        db: Annotated[SessionLocal, Depends(get_db)],
    ):
        from app.models.sys_permission import SysPermission
        from app.models.sys_role_perm import SysRolePerm
        from app.models.sys_user_role import SysUserRole

        # 查询用户角色
        user_roles = (
            db.query(SysRolePerm.perm_id)
            .join(SysUserRole, SysUserRole.role_id == SysRolePerm.role_id)
            .filter(SysUserRole.user_id == current_user.id)
            .all()
        )
        role_perm_ids = [r[0] for r in user_roles]

        # 查询权限点
        perm = (
            db.query(SysPermission)
            .filter(
                SysPermission.id.in_(role_perm_ids),
                SysPermission.code == perm_code,
            )
            .first()
        )
        if perm is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="无权限访问该资源",
            )
        # 返回用户对象而非 True：路由层需要 current_user.id 做数据范围与审计，
        # 返回布尔值会让 `Depends(require_perm(...))` 拿到 True，后续取属性直接崩。
        return current_user

    return permission_checker

def get_candidate_profile(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(security)],
    db: Annotated[SessionLocal, Depends(get_db)],
):
    """候选人 H5 专用依赖：校验 scope=candidate 的 token，返回其档案。

    与员工端 get_current_user 完全隔离：
    - 候选人 token 访问员工接口 → get_current_user 里 scope 检查 401
    - 员工 token 访问候选人接口 → 这里 scope 检查 401
    """
    from app.models.talent_profile import TalentProfile

    payload = decode_token(credentials.credentials)
    if payload is None or payload.get("scope") != "candidate":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="凭据无效",
            headers={"WWW-Authenticate": "Bearer"},
        )

    jti = payload.get("jti")
    if jti:
        from app.models.sys_token_blacklist import SysTokenBlacklist
        if db.get(SysTokenBlacklist, jti):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="登录状态已失效",
                headers={"WWW-Authenticate": "Bearer"},
            )

    profile = db.get(TalentProfile, int(payload.get("sub") or 0))
    # 已合并/已删除档案视为无效（合并后应由主档案链接继续访问）
    if profile is None or profile.deleted_at is not None or profile.status == "merged":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="档案不可访问",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return profile


def get_candidate_purpose(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(security)],
) -> str:
    """读取候选人 token 里的用途声明（服务端签发，客户端无法伪造）。"""
    payload = decode_token(credentials.credentials)
    if payload is None or payload.get("scope") != "candidate":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="凭据无效",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return payload.get("purpose") or ""


def require_candidate_purpose(expected: str):
    """候选人用途隔离：token 里的 purpose 由服务端按邀请记录签发，不可伪造。"""
    def checker(
        credentials: Annotated[HTTPAuthorizationCredentials, Depends(security)],
    ) -> None:
        payload = decode_token(credentials.credentials)
        if (
            payload is None
            or payload.get("scope") != "candidate"
            or payload.get("purpose") != expected
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="当前链接不支持该操作",
            )
    return checker
