"""
权限上下文 - M2 权限管道的地基
从 sys_role / sys_user_role / sys_data_scope 实时解析，不依赖 JWT 缓存
理由：权限收回必须即时生效（M1.5），JWT 里的 scope 会滞后 2 小时

关键红线（M1.4 / 权限基线验证报告）：
    scope=self 且 profile_id 为 None 时，必须返回空集，
    绝不能退化成「不加条件」——那等于全量查询。
"""
from dataclasses import dataclass, field
from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy import false

from app.models.sys_user import SysUser
from app.models.sys_role import SysRole
from app.models.sys_user_role import SysUserRole
from app.models.sys_role_perm import SysRolePerm
from app.models.sys_permission import SysPermission
from app.models.sys_data_scope import SysDataScope


@dataclass
class PermContext:
    """一次请求的权限上下文"""
    user_id: int
    username: str
    real_name: str
    roles: list[str] = field(default_factory=list)
    perms: set[str] = field(default_factory=set)
    scope_type: str = "self"          # all | dept | self
    dept_id: Optional[int] = None
    profile_id: Optional[int] = None
    subject_types: list[str] = field(default_factory=list)  # employee|candidate
    cross_dept: bool = False

    # ---------- 角色判定（供脱敏使用）----------
    @property
    def is_admin(self) -> bool:
        return "sys_admin" in self.roles

    @property
    def is_hr_lead(self) -> bool:
        return "hr_lead" in self.roles

    @property
    def is_hr_specialist(self) -> bool:
        return "hr_specialist" in self.roles

    @property
    def is_biz_lead(self) -> bool:
        return "biz_lead" in self.roles

    @property
    def is_employee_only(self) -> bool:
        """只有员工角色（无任何管理角色）"""
        return not (self.is_admin or self.is_hr_lead or self.is_hr_specialist or self.is_biz_lead)

    # ---------- 字段可见性（M1.3 三级）----------
    def can_see_l2_plain(self) -> bool:
        """手机号/邮箱明文（他人）"""
        return self.is_admin or self.is_hr_lead or self.is_hr_specialist

    def can_see_l3_plain(self) -> bool:
        """身份证/薪资明文（他人）"""
        return self.is_admin or self.is_hr_lead

    def can_see_salary(self) -> bool:
        """是否可见薪资类字段（含期望薪资）"""
        return self.is_admin or self.is_hr_lead

    def has_perm(self, code: str) -> bool:
        return code in self.perms


def load_perm_context(db: Session, user: SysUser) -> PermContext:
    """从数据库装配权限上下文（一次查询，避免 N+1）"""
    rows = (
        db.query(SysRole.code, SysDataScope.scope_type, SysDataScope.subject_types)
        .join(SysUserRole, SysUserRole.role_id == SysRole.id)
        .outerjoin(SysDataScope, SysDataScope.role_id == SysRole.id)
        .filter(SysUserRole.user_id == user.id)
        .all()
    )
    role_codes = [r[0] for r in rows]

    # 数据范围取「最宽」的一条：all > dept > self
    rank = {"all": 3, "dept": 2, "self": 1}
    best = None
    subject_types: list[str] = []
    for code, scope_type, subj in rows:
        st = scope_type or "self"
        if best is None or rank.get(st, 0) > rank.get(best, 0):
            best = st
        if subj:
            for s in str(subj).replace("[", "").replace("]", "").replace('"', "").split(","):
                s = s.strip()
                if s and s not in subject_types:
                    subject_types.append(s)

    perm_rows = (
        db.query(SysPermission.code)
        .join(SysRolePerm, SysRolePerm.perm_id == SysPermission.id)
        .join(SysUserRole, SysUserRole.role_id == SysRolePerm.role_id)
        .filter(SysUserRole.user_id == user.id)
        .all()
    )
    perms = {p[0] for p in perm_rows}

    return PermContext(
        user_id=int(user.id),
        username=user.username,
        real_name=user.real_name,
        roles=role_codes,
        perms=perms,
        scope_type=best or "self",
        dept_id=int(user.dept_id) if user.dept_id else None,
        profile_id=int(user.profile_id) if user.profile_id else None,
        subject_types=subject_types or ["employee", "candidate"],
        cross_dept="talent:cross_dept" in perms,
    )


def apply_scope(query, model, ctx: PermContext, cross_dept_requested: bool = False):
    """
    把行级权限注入到 SQLAlchemy 查询。

    这是「权限必须在 SQL 层注入」的落地——不靠 Controller 参数校验，
    否则传别的 deptId 就绕过了。
    """
    # all：全量（系统管理员 / HR 负责人）
    if ctx.scope_type == "all":
        return query

    # cross_dept：有 talent:cross_dept 权限且显式请求时才放开
    if cross_dept_requested and ctx.cross_dept:
        return query

    # dept：本部门；没有部门则视为无数据
    if ctx.scope_type == "dept":
        if not ctx.dept_id:
            return query.filter(false())
        return query.filter(model.dept_id == ctx.dept_id)

    # self：只看本人；profile_id 为空必须返回空集，不能退化成全量
    if ctx.profile_id is None:
        return query.filter(false())
    return query.filter(model.id == ctx.profile_id)
