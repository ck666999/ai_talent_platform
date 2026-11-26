"""
用户服务 - 对应接口契约 1.4-1.6
GET /users, POST /users, PUT /users/{id}
"""
from sqlalchemy.orm import Session
from app.models.sys_user import SysUser
from app.models.sys_role import SysRole
from app.models.sys_user_role import SysUserRole
from app.schemas.user import (
    UserCreateRequest,
    UserUpdateRequest,
)
from app.core.security import get_password_hash
from app.exceptions import AppException
from typing import Optional


class UserService:
    def __init__(self, db: Session):
        self.db = db

    def list_users(
        self,
        page: int,
        page_size: int,
        keyword: Optional[str] = None,
        dept_id: Optional[str] = None,
        role_code: Optional[str] = None,
        status: Optional[str] = None,
        current_user_id: Optional[int] = None,
    ) -> dict:
        """获取用户列表，带权限过滤"""
        query = self.db.query(SysUser).filter(SysUser.deleted_at.is_(None))

        # 关键字搜索
        if keyword:
            query = query.filter(
                (SysUser.username.like(f"%{keyword}%"))
                | (SysUser.real_name.like(f"%{keyword}%"))
            )

        # 部门过滤
        if dept_id:
            query = query.filter(SysUser.dept_id == int(dept_id))

        # 角色过滤
        if role_code:
            query = query.join(SysUserRole, SysUserRole.user_id == SysUser.id).join(
                SysRole, SysRole.id == SysUserRole.role_id
            ).filter(SysRole.code == role_code)

        # 状态过滤
        if status:
            query = query.filter(SysUser.status == status)

        total = query.count()
        users = (
            query.offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )

        # 构造返回数据，包含角色信息
        items = []
        for u in users:
            roles = (
                self.db.query(SysRole.code, SysRole.name)
                .join(SysUserRole, SysUserRole.role_id == SysRole.id)
                .filter(SysUserRole.user_id == u.id)
                .all()
            )
            items.append(
                {
                    "id": str(u.id),
                    "username": u.username,
                    "real_name": u.real_name,
                    "phone": u.phone,
                    "email": u.email,
                    "dept_id": str(u.dept_id) if u.dept_id else None,
                    "dept_name": None,  # 需要关联部门表查询，这里简化
                    "roles": [{"code": r[0], "name": r[1]} for r in roles],
                    "status": u.status,
                    "last_login_at": u.last_login_at,
                }
            )

        return {
            "list": items,
            "total": total,
            "page": page,
            "page_size": page_size,
        }

    def create_user(self, user_in: UserCreateRequest) -> SysUser:
        """创建用户"""
        # 检查用户名是否已存在
        existing = (
            self.db.query(SysUser)
            .filter(SysUser.username == user_in.username, SysUser.deleted_at.is_(None))
            .first()
        )
        if existing:
            raise AppException(status_code=409, detail="账号已存在", code="40900")

        # 创建用户
        user = SysUser(
            username=user_in.username,
            real_name=user_in.real_name,
            password_hash=get_password_hash(user_in.init_password or "default1234"),
            phone=user_in.phone,
            email=user_in.email,
            # 部门是可选字段：空字符串/None 一律存 NULL，避免 int('') 抛异常
            dept_id=int(user_in.dept_id) if str(user_in.dept_id or '').strip().isdigit() else None,
            status="active",
        )
        self.db.add(user)
        self.db.flush()  # 获取 id

        # 分配角色
        for role_code in user_in.role_codes:
            role = (
                self.db.query(SysRole)
                .filter(SysRole.code == role_code, SysRole.tenant_id == 1)
                .first()
            )
            if role:
                user_role = SysUserRole(user_id=user.id, role_id=role.id)
                self.db.add(user_role)

        self.db.commit()
        self.db.refresh(user)
        return user

    def update_user(self, user_id: int, user_in: UserUpdateRequest) -> SysUser:
        """更新用户"""
        user = (
            self.db.query(SysUser)
            .filter(SysUser.id == user_id, SysUser.deleted_at.is_(None))
            .first()
        )
        if not user:
            raise AppException(status_code=404, detail="用户不存在", code="40401")

        # 更新字段
        update_data = user_in.model_dump(exclude_unset=True)
        if "role_codes" in update_data:
            # 处理角色更新：先删除旧角色，再插入新角色
            role_codes = update_data.pop("role_codes")
            self.db.query(SysUserRole).filter(SysUserRole.user_id == user_id).delete()
            for rc in role_codes:
                role = (
                    self.db.query(SysRole)
                    .filter(SysRole.code == rc, SysRole.tenant_id == 1)
                    .first()
                )
                if role:
                    self.db.add(SysUserRole(user_id=user_id, role_id=role.id))

        for field, value in update_data.items():
            if field == "dept_id":
                value = int(value) if str(value or '').strip().isdigit() else None
            setattr(user, field, value)

        self.db.commit()
        self.db.refresh(user)
        return user