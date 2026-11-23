"""
部门服务 - 对应接口契约 1.9-1.12
GET /depts/tree, POST /depts, PUT /depts/{id}, DELETE /depts/{id}
"""
from sqlalchemy.orm import Session
from app.models.sys_dept import SysDept
from app.exceptions import AppException


class DeptService:
    def __init__(self, db: Session):
        self.db = db

    def list_dept_tree(self, with_count: bool = False) -> list[dict]:
        """获取部门树"""
        depts = (
            self.db.query(SysDept)
            .filter(SysDept.deleted_at.is_(None))
            .order_by(SysDept.sort_no)
            .all()
        )

        # 构建树形结构
        dept_map = {}
        for d in depts:
            dept_map[d.id] = {
                "id": str(d.id),
                "name": d.name,
                "parent_id": str(d.parent_id) if d.parent_id else None,
                "path": d.path,
                "headcount": 0,
                "children": [],
            }

        # 如果需要统计人数
        if with_count:
            from sqlalchemy import func
            from app.models.sys_user import SysUser
            user_counts = (
                # 注意：func 来自 sqlalchemy，不是 self.db.func —— 后者不存在，
                # 会让 GET /depts/tree?with_count=true 直接 500
                self.db.query(SysUser.dept_id, func.count(SysUser.id))
                .filter(SysUser.deleted_at.is_(None))
                .group_by(SysUser.dept_id)
                .all()
            )
            count_map = {d[0]: d[1] for d in user_counts}
            for d_id, d_info in dept_map.items():
                d_info["headcount"] = count_map.get(d_id, 0)

        # 构建树
        root = []
        for d in depts:
            node = dept_map[d.id]
            if d.parent_id and d.parent_id in dept_map:
                dept_map[d.parent_id]["children"].append(node)
            else:
                root.append(node)

        return root

    def create_dept(self, dept_in) -> SysDept:
        """新建部门"""
        # 检查同级下名称是否重复
        existing = (
            self.db.query(SysDept)
            .filter(
                SysDept.parent_id == dept_in.parent_id,
                SysDept.name == dept_in.name,
                SysDept.deleted_at.is_(None),
            )
            .first()
        )
        if existing:
            raise AppException(
                status_code=409,
                detail="同级下名称重复",
                code="40900",
            )

        dept = SysDept(
            parent_id=dept_in.parent_id,
            name=dept_in.name,
            leader_id=dept_in.leader_id,
            sort_no=dept_in.sort_no,
        )
        self.db.add(dept)
        self.db.flush()

        # 构建路径
        if dept.parent_id:
            parent = self.db.query(SysDept).filter(SysDept.id == dept.parent_id).first()
            if parent:
                dept.path = f"{parent.path}{dept.id}/"
            else:
                dept.path = f"/{dept.id}/"
        else:
            dept.path = f"/{dept.id}/"

        self.db.commit()
        self.db.refresh(dept)
        return dept

    def update_dept(self, dept_id: int, dept_in) -> SysDept:
        """编辑部门"""
        dept = (
            self.db.query(SysDept)
            .filter(SysDept.id == dept_id, SysDept.deleted_at.is_(None))
            .first()
        )
        if not dept:
            raise AppException(status_code=404, detail="部门不存在", code="40401")

        # 更新字段
        if dept_in.name is not None:
            dept.name = dept_in.name
        if dept_in.leader_id is not None:
            dept.leader_id = dept_in.leader_id
        if dept_in.sort_no is not None:
            dept.sort_no = dept_in.sort_no

        # 如果变更父级，需要更新 path
        if dept_in.parent_id is not None and dept_in.parent_id != dept.parent_id:
            dept.parent_id = dept_in.parent_id
            if dept.parent_id:
                parent = (
                    self.db.query(SysDept)
                    .filter(SysDept.id == dept.parent_id)
                    .first()
                )
                if parent:
                    dept.path = f"{parent.path}{dept.id}/"
                else:
                    dept.path = f"/{dept.id}/"
            else:
                dept.path = f"/{dept.id}/"

        self.db.commit()
        self.db.refresh(dept)
        return dept

    def delete_dept(self, dept_id: int) -> None:
        """删除部门，有人员或子部门时返回 40900"""
        # 检查是否有子部门
        child_count = (
            self.db.query(SysDept)
            .filter(SysDept.parent_id == dept_id, SysDept.deleted_at.is_(None))
            .count()
        )
        if child_count > 0:
            raise AppException(
                status_code=409,
                detail=f"存在 {child_count} 个子部门，无法删除",
                code="40900",
            )

        # 检查是否有用户
        from app.models.sys_user import SysUser
        user_count = (
            self.db.query(SysUser)
            .filter(SysUser.dept_id == dept_id, SysUser.deleted_at.is_(None))
            .count()
        )
        if user_count > 0:
            raise AppException(
                status_code=409,
                detail=f"存在 {user_count} 名人员，无法删除",
                code="40900",
            )

        # 逻辑删除
        dept = (
            self.db.query(SysDept)
            .filter(SysDept.id == dept_id)
            .first()
        )
        if dept:
            dept.deleted_at = self.db.func.now()
            self.db.commit()