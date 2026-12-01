"""
认证服务 - 对应接口契约 1.1-1.3
POST /auth/login, POST /auth/refresh, POST /auth/logout
"""
from sqlalchemy.orm import Session
from app.models.sys_user import SysUser
from app.models.sys_role import SysRole
from app.models.sys_user_role import SysUserRole
from app.models.sys_role_perm import SysRolePerm
from app.models.sys_permission import SysPermission
from app.models.sys_data_scope import SysDataScope
from app.core.security import (
    verify_password,
    get_password_hash,
    create_access_token,
    create_refresh_token,
    decode_token,
)
from app.core.config import settings
from app.exceptions import AppException
from typing import Optional


class AuthService:
    def __init__(self, db: Session):
        self.db = db

    # 登录失败锁定策略（M1 安全基线）：连续 5 次失败锁 15 分钟
    MAX_FAIL_COUNT = 5
    LOCK_MINUTES = 15

    def authenticate_user(self, username: str, password: str) -> Optional[SysUser]:
        """验证用户名密码，返回用户对象或 None。
        带失败计数与锁定：连续失败 5 次锁 15 分钟，成功登录清零。
        """
        from datetime import datetime, timedelta

        user = (
            self.db.query(SysUser)
            .filter(SysUser.username == username, SysUser.deleted_at.is_(None))
            .first()
        )
        if not user:
            return None

        # 锁定期内直接拒绝（即使密码正确）
        if user.locked_until and user.locked_until > datetime.now():
            remain = int((user.locked_until - datetime.now()).total_seconds() // 60) + 1
            raise AppException(
                status_code=423,
                detail=f"账号已锁定，请 {remain} 分钟后再试",
                code="40105",
            )

        if not verify_password(password, user.password_hash):
            user.fail_count = (user.fail_count or 0) + 1
            if user.fail_count >= self.MAX_FAIL_COUNT:
                user.locked_until = datetime.now() + timedelta(minutes=self.LOCK_MINUTES)
                user.fail_count = 0  # 锁定期满后从零开始计数
                self.db.commit()
                raise AppException(
                    status_code=423,
                    detail=f"密码错误次数过多，账号锁定 {self.LOCK_MINUTES} 分钟",
                    code="40105",
                )
            self.db.commit()
            return None

        if user.status != "active":
            return None

        # 登录成功：清零失败计数与锁定标记
        if user.fail_count or user.locked_until:
            user.fail_count = 0
            user.locked_until = None
            self.db.commit()
        return user

    def login(self, username: str, password: str) -> dict:
        """登录，返回 token 和用户信息"""
        user = self.authenticate_user(username, password)
        if not user:
            raise AppException(
                status_code=401,
                detail="账号或密码错误",
                code="40102",
            )

        # 获取用户角色和权限
        user_roles = (
            self.db.query(SysRole)
            .join(SysUserRole, SysUserRole.role_id == SysRole.id)
            .filter(SysUserRole.user_id == user.id)
            .all()
        )

        role_codes = [r.code for r in user_roles]
        role_names = [r.name for r in user_roles]

        # 获取权限点
        perms = (
            self.db.query(SysPermission.code)
            .join(SysRolePerm, SysRolePerm.perm_id == SysPermission.id)
            .join(SysUserRole, SysUserRole.role_id == SysRolePerm.role_id)
            .filter(SysUserRole.user_id == user.id)
            .all()
        )
        perm_codes = [p[0] for p in perms]

        # 获取数据范围
        data_scopes = (
            self.db.query(SysDataScope)
            .join(SysUserRole, SysUserRole.role_id == SysDataScope.role_id)
            .filter(SysUserRole.user_id == user.id)
            .all()
        )
        scope_type = "self"
        subject_types = []
        for ds in data_scopes:
            if ds.scope_type == "all":
                scope_type = "all"
                break
            elif ds.scope_type == "dept" and scope_type != "all":
                scope_type = "dept"
            elif ds.scope_type == "self" and scope_type not in ("all", "dept"):
                scope_type = "self"
            if ds.subject_types:
                subject_types.extend(ds.subject_types.split(","))

        # 获取部门信息
        dept_id = str(user.dept_id) if user.dept_id else None
        dept_name = None
        if user.dept_id:
            from app.models.sys_dept import SysDept

            dept = self.db.query(SysDept).filter(SysDept.id == user.dept_id).first()
            if dept:
                dept_name = dept.name

        # 生成 token
        access_token = create_access_token(subject=user.username)
        refresh_token = create_refresh_token(subject=user.username)

        # 更新最后登录时间
        from datetime import datetime

        user.last_login_at = datetime.now()
        self.db.commit()

        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
            "user": {
                "id": str(user.id),
                "name": user.real_name,
                "username": user.username,
                "role_code": role_codes[0] if role_codes else "",
                "role_name": role_names[0] if role_names else "",
                "dept_id": dept_id,
                "dept_name": dept_name,
                "data_scope": scope_type,
                "perms": perm_codes,
            },
        }

    def refresh(self, refresh_token: str) -> dict:
        """刷新访问令牌。轮换：旧 refreshToken 的 jti 拉黑，防重放。"""
        from datetime import datetime
        from app.core.security import decode_token
        from app.models.sys_token_blacklist import SysTokenBlacklist

        payload = decode_token(refresh_token)
        if payload is None or payload.get("type") != "refresh":
            raise AppException(
                status_code=401,
                detail="refreshToken 过期，需重新登录",
                code="40101",
            )

        # 已被轮换拉黑的 refreshToken 不可再用
        jti = payload.get("jti")
        if jti and self.db.get(SysTokenBlacklist, jti):
            raise AppException(
                status_code=401,
                detail="refreshToken 已失效，需重新登录",
                code="40101",
            )

        username = payload.get("sub")
        user = (
            self.db.query(SysUser)
            .filter(SysUser.username == username, SysUser.deleted_at.is_(None))
            .first()
        )
        if not user or user.status != "active":
            raise AppException(
                status_code=401,
                detail="refreshToken 过期，需重新登录",
                code="40101",
            )

        # 轮换：作废旧 refreshToken
        if jti:
            exp = payload.get("exp")
            if not self.db.get(SysTokenBlacklist, jti):
                self.db.add(SysTokenBlacklist(
                    jti=jti,
                    user_id=user.id,
                    expire_at=datetime.utcfromtimestamp(exp) if exp else datetime.now(),
                    created_at=datetime.now(),
                ))
                self.db.commit()

        access_token = create_access_token(subject=user.username)
        return {
            "access_token": access_token,
            "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        }

    def logout(self, token: str) -> None:
        """登出：将 token 的 jti 写入 MySQL 黑名单，使其在过期前即时失效。
        （设计说明：项目无 Redis 依赖，登出频率低，MySQL 表足够；
        条目过期后可由清理任务删除。）"""
        from datetime import datetime
        from app.core.security import decode_token
        from app.models.sys_token_blacklist import SysTokenBlacklist

        payload = decode_token(token)
        if not payload:
            return  # 无效 token 无需拉黑，登出保持幂等
        jti = payload.get("jti")
        exp = payload.get("exp")
        if not jti or not exp:
            return  # 旧格式 token（无 jti），自然过期兜底
        if self.db.get(SysTokenBlacklist, jti):
            return
        self.db.add(SysTokenBlacklist(
            jti=jti,
            user_id=None,
            expire_at=datetime.utcfromtimestamp(exp),
            created_at=datetime.now(),
        ))
        self.db.commit()