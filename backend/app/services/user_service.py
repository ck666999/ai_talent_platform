"""
用户服务 - 对应接口契约 1.4-1.6 及 1.6.1
GET /users, POST /users, PUT /users/{id}, DELETE /users/{id}
"""
from datetime import datetime
from sqlalchemy.orm import Session
from app.models.sys_user import SysUser
from app.models.sys_role import SysRole
from app.models.sys_user_role import SysUserRole
from app.models.talent_profile import TalentProfile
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

    def list_bindable_profiles(self, current_user_id: Optional[int] = None) -> list:
        """列出可绑定的档案：未被任何账号占用的 + 已绑给当前账号的（编辑时回显）。

        排除已删除、已合并的档案。供管理员在用户管理页下拉选择。
        """
        bound_ids = {
            r[0] for r in self.db.query(SysUser.profile_id).filter(
                SysUser.profile_id.isnot(None), SysUser.deleted_at.is_(None)
            ).all()
        }
        own_pid = None
        if current_user_id is not None:
            own_pid = self.db.query(SysUser.profile_id).filter(SysUser.id == current_user_id).scalar()
            if own_pid:
                own_pid = int(own_pid)
                bound_ids.discard(own_pid)  # 当前账号自己的档案仍可选（回显）

        query = self.db.query(TalentProfile).filter(
            TalentProfile.deleted_at.is_(None), TalentProfile.status != "merged"
        )
        rows = query.order_by(TalentProfile.id).all()
        return [
            {
                "id": str(p.id),
                "name": p.name,
                "subject_type": p.subject_type,
                "status": p.status,
                "dept_id": str(p.dept_id) if p.dept_id else None,
                "company": p.latest_company,
                "position": p.latest_position,
                "bound": p.id in bound_ids,
            }
            for p in rows
        ]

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
            profile = (
                self.db.query(TalentProfile.name)
                .filter(TalentProfile.id == u.profile_id, TalentProfile.deleted_at.is_(None))
                .first()
                if u.profile_id else None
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
                    "profile_id": str(u.profile_id) if u.profile_id else None,
                    "profile_name": profile[0] if profile else None,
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

    def _validate_profile_id(self, profile_id, exclude_user_id: Optional[int] = None) -> Optional[int]:
        """校验档案绑定参数，返回规范的 int profile_id 或 None（解绑）。

        规则（用户 2026-11-27 确认）：一个档案只能被一个账号绑定。
        - 空字符串/None → None（解绑）
        - 档案不存在、已删除、已合并 → 404
        - 档案已被其他未删除账号占用 → 409
        """
        raw = str(profile_id or '').strip()
        if not raw:
            return None
        if not raw.isdigit():
            raise AppException(status_code=400, detail="档案 ID 非法", code="40000")
        pid = int(raw)
        profile = (
            self.db.query(TalentProfile)
            .filter(
                TalentProfile.id == pid,
                TalentProfile.deleted_at.is_(None),
                TalentProfile.status != "merged",
            )
            .first()
        )
        if not profile:
            raise AppException(status_code=404, detail="档案不存在或不可用", code="40401")
        # 唯一性：一个档案只能绑一个账号（排除正在编辑的账号自身）
        q = self.db.query(SysUser.id).filter(
            SysUser.profile_id == pid, SysUser.deleted_at.is_(None)
        )
        if exclude_user_id is not None:
            q = q.filter(SysUser.id != exclude_user_id)
        if q.first():
            raise AppException(
                status_code=409, detail="该档案已绑定其他账号（一个档案只能绑一个账号）", code="40900"
            )
        return pid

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

        # 档案绑定校验（一个档案只能绑一个账号）
        profile_id = self._validate_profile_id(user_in.profile_id)

        # 创建用户
        user = SysUser(
            username=user_in.username,
            real_name=user_in.real_name,
            password_hash=get_password_hash(user_in.init_password or "default1234"),
            phone=user_in.phone,
            email=user_in.email,
            # 部门是可选字段：空字符串/None 一律存 NULL，避免 int('') 抛异常
            dept_id=int(user_in.dept_id) if str(user_in.dept_id or '').strip().isdigit() else None,
            profile_id=profile_id,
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

        # 档案绑定：显式传 profile_id（含 null 解绑）才处理；未传则保持原绑定
        if "profile_id" in update_data:
            update_data["profile_id"] = self._validate_profile_id(
                update_data["profile_id"], exclude_user_id=user_id
            )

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

    def delete_user(self, user_id: int, operator_id: Optional[int] = None) -> dict:
        """删除用户（契约 1.6.1）。

        采用软删除而非物理 DELETE：库中有 31 列逻辑引用 user_id（操作日志、
        通知、测评创建人、部门负责人等），物理删除会留下大量孤儿数据且不可回滚。
        业务效果上账号立即失效：status=disabled + 剥离全部角色 + deleted_at，
        列表查询统一过滤 deleted_at IS NULL，用户随即不可见；旧 token 也会因
        status != active 被 get_current_user 拒绝。
        """
        user = (
            self.db.query(SysUser)
            .filter(SysUser.id == user_id, SysUser.deleted_at.is_(None))
            .first()
        )
        if not user:
            raise AppException(status_code=404, detail="用户不存在或已删除", code="40401")

        if operator_id is not None and int(operator_id) == int(user.id):
            raise AppException(status_code=409, detail="不能删除当前登录账号", code="40901")

        # 保护：不允许删除最后一个可用的系统管理员，否则系统失去管理入口
        admin_role_id = (
            self.db.query(SysRole.id).filter(SysRole.code == "sys_admin").scalar()
        )
        if admin_role_id and self.db.query(SysUserRole).filter(
            SysUserRole.user_id == user_id,
            SysUserRole.role_id == admin_role_id,
        ).first():
            active_admins = (
                self.db.query(SysUser.id)
                .join(SysUserRole, SysUserRole.user_id == SysUser.id)
                .filter(
                    SysUserRole.role_id == admin_role_id,
                    SysUser.status == "active",
                    SysUser.deleted_at.is_(None),
                )
                .distinct()
                .count()
            )
            if active_admins <= 1:
                raise AppException(
                    status_code=409,
                    detail="不能删除最后一个系统管理员",
                    code="40902",
                )

        now = datetime.now()
        revoked = (
            self.db.query(SysUserRole)
            .filter(SysUserRole.user_id == user_id)
            .delete(synchronize_session=False)
        )
        user.status = "disabled"
        user.deleted_at = now
        self.db.commit()

        return {
            "id": str(user.id),
            "username": user.username,
            "revoked_roles": revoked,
            "status": "disabled",
            "deleted_at": now.isoformat(),
        }