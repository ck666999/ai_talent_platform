"""
角色服务 - 对应接口契约 1.7-1.8
GET /roles, PUT /roles/{id}/perms
"""
from sqlalchemy.orm import Session
from app.models.sys_role import SysRole
from app.models.sys_permission import SysPermission
from app.models.sys_role_perm import SysRolePerm
from app.models.sys_data_scope import SysDataScope
from app.exceptions import AppException
from typing import Optional


class RoleService:
    def __init__(self, db: Session):
        self.db = db

    def list_roles(
        self,
        page: int,
        page_size: int,
        keyword: Optional[str] = None,
    ) -> dict:
        """获取角色列表"""
        query = self.db.query(SysRole)

        if keyword:
            query = query.filter(
                (SysRole.code.like(f"%{keyword}%"))
                | (SysRole.name.like(f"%{keyword}%"))
            )

        total = query.count()
        roles = (
            query.offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )

        items = []
        for r in roles:
            # 统计用户数
            from app.models.sys_user_role import SysUserRole
            user_count = (
                self.db.query(SysUserRole)
                .filter(SysUserRole.role_id == r.id)
                .count()
            )

            # 获取数据范围
            ds = (
                self.db.query(SysDataScope)
                .filter(SysDataScope.role_id == r.id)
                .first()
            )
            data_scope = None
            if ds:
                data_scope = {
                    "scope_type": ds.scope_type,
                    "subject_types": ds.subject_types.split(",") if ds.subject_types else [],
                }

            items.append(
                {
                    "id": str(r.id),
                    "code": r.code,
                    "name": r.name,
                    "is_builtin": r.is_builtin,
                    "user_count": user_count,
                    "data_scope": data_scope,
                }
            )

        return {
            "list": items,
            "total": total,
            "page": page,
            "page_size": page_size,
        }

    def configure_role_perms(
        self,
        role_id: int,
        perm_codes: list[str],
        data_scope: dict,
    ) -> int:
        """配置角色权限点，返回受影响用户数"""
        role = (
            self.db.query(SysRole)
            .filter(SysRole.id == role_id)
            .first()
        )
        if not role:
            raise AppException(status_code=404, detail="角色不存在", code="40401")

        # 获取权限点 ID
        perms = (
            self.db.query(SysPermission)
            .filter(SysPermission.code.in_(perm_codes))
            .all()
        )
        perm_ids = [p.id for p in perms]

        # 删除旧权限
        self.db.query(SysRolePerm).filter(SysRolePerm.role_id == role_id).delete()

        # 插入新权限
        for pid in perm_ids:
            self.db.add(SysRolePerm(role_id=role_id, perm_id=pid))

        # 更新数据范围
        ds = (
            self.db.query(SysDataScope)
            .filter(SysDataScope.role_id == role_id)
            .first()
        )
        if ds:
            ds.scope_type = data_scope.get("scopeType", "dept")
            ds.subject_types = ",".join(data_scope.get("subjectTypes", []))
        else:
            ds = SysDataScope(
                role_id=role_id,
                scope_type=data_scope.get("scopeType", "dept"),
                subject_types=",".join(data_scope.get("subjectTypes", [])),
            )
            self.db.add(ds)

        self.db.commit()

        # 返回受影响用户数（简化：返回角色下用户数）
        from app.models.sys_user_role import SysUserRole
        affected = (
            self.db.query(SysUserRole)
            .filter(SysUserRole.role_id == role_id)
            .count()
        )
        return affected
    # ---------- 权限矩阵支撑（只读） ----------

    MODULE_NAMES = {
        "m1": "权限与组织",
        "m2": "人才档案",
        "m3": "知识库",
        "m4": "问数",
        "m5": "测评",
        "m6": "岗位与培训",
        "m7": "编排",
        "m8": "工作台",
    }

    def list_all_perms(self) -> dict:
        """全部权限点，按模块分组，供权限矩阵渲染。"""
        perms = self.db.query(SysPermission).order_by(SysPermission.module, SysPermission.sort_no, SysPermission.id).all()
        modules: dict[str, list] = {}
        for p in perms:
            modules.setdefault(p.module, []).append({"code": p.code, "name": p.name, "type": p.type})
        return {
            "modules": [
                {"module": m, "moduleName": self.MODULE_NAMES.get(m, m), "perms": plist}
                for m, plist in modules.items()
            ]
        }

    def get_role_detail(self, role_id: int) -> dict:
        """角色详情：含当前权限码与数据范围，供矩阵回填。"""
        role = self.db.query(SysRole).filter(SysRole.id == role_id).first()
        if not role:
            raise AppException(status_code=404, detail="角色不存在", code="40401")

        codes = [
            r[0]
            for r in self.db.query(SysPermission.code)
            .join(SysRolePerm, SysRolePerm.perm_id == SysPermission.id)
            .filter(SysRolePerm.role_id == role_id)
            .all()
        ]
        ds = self.db.query(SysDataScope).filter(SysDataScope.role_id == role_id).first()
        data_scope = None
        if ds:
            data_scope = {
                "scopeType": ds.scope_type,
                "subjectTypes": ds.subject_types.split(",") if ds.subject_types else [],
            }
        return {
            "id": str(role.id),
            "code": role.code,
            "name": role.name,
            "isBuiltin": bool(role.is_builtin),
            "permCodes": codes,
            "dataScope": data_scope,
        }
